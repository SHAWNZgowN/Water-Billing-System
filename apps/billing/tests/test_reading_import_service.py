"""Unit and integration tests for ReadingImportService.

Covers:
- Missing headers
- Invalid file extensions / empty files / file size limits
- Unknown accounts and meters
- Inactive and mismatched meters
- Invalid numbers and negative current readings
- Negative consumption rejection
- Duplicate rows within file and existing readings in database
- Previous reading calculation (approved reading vs meter initial reading)
- Abnormal consumption flagging
- Source retention
- Preview without creating MeterReadings
- Explicit confirmation to Pending MeterReadings
- Transactional rollback on confirmation failure
- Role-based permissions
"""

import io
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.billing.imports import reading_csv
from apps.billing.models import (
    AuditLog,
    MeterReading,
    ReadingImportBatch,
    ReadingImportRow,
)
from apps.billing.services import ReadingImportService
from apps.billing.tests.factories import (
    BillingClerkUserFactory,
    MeterFactory,
    MeterReadingFactory,
    SupervisorUserFactory,
    WaterAccountFactory,
)


@pytest.fixture
def supervisor(db):
    return SupervisorUserFactory(username="supervisor1")


@pytest.fixture
def sample_account_and_meter(db):
    account = WaterAccountFactory(account_number="ACC-001", status="active")
    meter = MeterFactory(
        account=account,
        serial_number="MTR-001",
        initial_reading=Decimal("10.000"),
        is_active=True,
    )
    return account, meter


def create_csv_file(rows: list[dict], headers: list[str] = None) -> io.BytesIO:
    """Helper to generate an in-memory CSV file."""
    if headers is None:
        headers = [
            "account_number",
            "meter_serial_number",
            "billing_period",
            "reading_date",
            "current_reading",
            "remarks",
        ]
    content = ",".join(headers) + "\n"
    for r in rows:
        line = ",".join(str(r.get(h, "")) for h in headers) + "\n"
        content += line
    return io.BytesIO(content.encode("utf-8"))


@pytest.mark.django_db
class TestReadingImportValidationBoundary:
    def test_non_csv_extension_rejected(self, supervisor):
        f = io.BytesIO(b"some content")
        with pytest.raises(ValidationError, match="Only CSV files"):
            ReadingImportService.preview_import(f, "readings.xlsx", supervisor)

    def test_empty_file_rejected(self, supervisor):
        f = io.BytesIO(b"")
        with pytest.raises(ValidationError, match="The uploaded CSV file is empty."):
            ReadingImportService.preview_import(f, "readings.csv", supervisor)

    def test_missing_required_headers(self, supervisor):
        f = io.BytesIO(b"account_number,current_reading\nACC-1,20.0\n")
        with pytest.raises(ValidationError, match="Missing required CSV headers"):
            ReadingImportService.preview_import(f, "readings.csv", supervisor)

    def test_canonical_header_wins_over_alias(self, supervisor, sample_account_and_meter):
        """A file carrying both spellings uses the canonical column, not the leftmost."""
        account, meter = sample_account_and_meter
        csv_data = (
            "account,account_number,meter_serial_number,billing_period,"
            "reading_date,current_reading\n"
            f"WRONG,{account.account_number},{meter.serial_number},2026-01,"
            "2026-01-15,15.000\n"
        ).encode("utf-8")

        batch = ReadingImportService.preview_import(
            io.BytesIO(csv_data), "readings_both.csv", supervisor
        )
        assert batch.valid_rows_count == 1
        assert batch.rows.first().account_number == account.account_number

    def test_two_aliases_without_canonical_rejected(self, supervisor):
        """No canonical header to prefer, so the tie is unresolvable."""
        csv_data = (
            "account,account_no,meter_serial_number,billing_period,"
            "reading_date,current_reading\n"
            "WRONG,ACC-001,MTR-001,2026-01,2026-01-15,15.000\n"
        ).encode("utf-8")
        with pytest.raises(ValidationError, match="Ambiguous CSV headers for 'account_number'"):
            ReadingImportService.preview_import(
                io.BytesIO(csv_data), "readings_dup.csv", supervisor
            )

    def test_ambiguity_error_names_operator_headers(self, supervisor):
        """The message quotes the file's own headers, so it is actionable."""
        csv_data = (
            "Account No,account-no,meter_serial_number,billing_period,"
            "reading_date,current_reading\n"
            "A,B,M,2026-01,2026-01-15,15.000\n"
        ).encode("utf-8")
        with pytest.raises(ValidationError) as exc:
            ReadingImportService.preview_import(
                io.BytesIO(csv_data), "readings_dup.csv", supervisor
            )
        message = exc.value.messages[0]
        assert "'Account No'" in message
        assert "'account-no'" in message
        assert "column 1" in message and "column 2" in message

    def test_missing_and_ambiguous_headers_reported_together(self, supervisor):
        """One upload lists every header problem, not just the first."""
        csv_data = (
            "account,account_no,meter_serial_number,reading_date,current_reading\n"
            "A,B,M,2026-01-15,15.000\n"
        ).encode("utf-8")
        with pytest.raises(ValidationError) as exc:
            ReadingImportService.preview_import(
                io.BytesIO(csv_data), "readings_dup.csv", supervisor
            )
        message = exc.value.messages[0]
        assert "Missing required CSV headers: billing_period." in message
        assert "Ambiguous CSV headers for 'account_number'" in message

    def test_duplicate_remarks_column_does_not_block_import(
        self, supervisor, sample_account_and_meter
    ):
        """Remarks feeds no validation, so a spare notes column is not fatal."""
        account, meter = sample_account_and_meter
        csv_data = (
            "account_number,meter_serial_number,billing_period,reading_date,"
            "current_reading,remarks,notes\n"
            f"{account.account_number},{meter.serial_number},2026-01,"
            "2026-01-15,15.000,Canonical,Ignored\n"
        ).encode("utf-8")

        batch = ReadingImportService.preview_import(
            io.BytesIO(csv_data), "readings_remarks.csv", supervisor
        )
        assert batch.valid_rows_count == 1
        assert batch.rows.first().remarks == "Canonical"

    @pytest.mark.parametrize(
        "canon,alias",
        [
            ("account_number", "account"),
            ("account_number", "account_no"),
            ("meter_serial_number", "meter_serial"),
            ("meter_serial_number", "meter_number"),
            ("meter_serial_number", "serial_number"),
            ("billing_period", "period"),
            ("reading_date", "date"),
            ("current_reading", "reading"),
            ("remarks", "remark"),
            ("remarks", "notes"),
        ],
    )
    def test_documented_aliases_resolve(
        self, supervisor, sample_account_and_meter, canon, alias
    ):
        """Every alias in REQUIRED_HEADERS still satisfies its field."""
        account, meter = sample_account_and_meter
        values = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "15.000",
            "remarks": "Ok",
        }
        headers = [alias if name == canon else name for name in values]
        csv_data = (",".join(headers) + "\n" + ",".join(values.values()) + "\n").encode("utf-8")

        batch = ReadingImportService.preview_import(
            io.BytesIO(csv_data), "readings_alias.csv", supervisor
        )
        assert batch.valid_rows_count == 1
        assert batch.error_rows_count == 0

    def test_utf8_sig_bom_supported(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        csv_data = (
            "\ufeffaccount_number,meter_serial_number,billing_period,reading_date,current_reading\n"
            f"{account.account_number},{meter.serial_number},2026-01,2026-01-15,15.000\n"
        ).encode("utf-8")
        batch = ReadingImportService.preview_import(
            io.BytesIO(csv_data), "readings_bom.csv", supervisor
        )
        assert batch.valid_rows_count == 1
        assert batch.error_rows_count == 0

    def test_header_case_and_whitespace_tolerance(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        csv_data = (
            "Account Number, Meter Serial Number , Billing Period, "
            "Reading Date , Current Reading , Remarks\n"
            f"{account.account_number},{meter.serial_number},2026-01,2026-01-15,15.000,Ok\n"
        ).encode("utf-8")

        batch = ReadingImportService.preview_import(
            io.BytesIO(csv_data), "readings_case.csv", supervisor
        )
        assert batch.valid_rows_count == 1
        assert batch.error_rows_count == 0

    def test_file_size_limit_exceeded(self, supervisor, settings):
        settings.METER_READING_CSV_MAX_SIZE = 100  # 100 bytes limit
        large_content = b"a" * 150
        with pytest.raises(ValidationError, match="File size .* exceeds limit"):
            ReadingImportService.preview_import(
                io.BytesIO(large_content), "readings.csv", supervisor
            )

    def test_permission_denied_for_non_supervisor(self, sample_account_and_meter):
        clerk = BillingClerkUserFactory()
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "15.000",
                }
            ]
        )
        with pytest.raises(PermissionDenied):
            ReadingImportService.preview_import(csv_file, "readings.csv", clerk)

    def test_read_content_bytes_types(self):
        # Bytes input
        assert reading_csv.read_content_bytes(b"abc") == b"abc"
        # Str input
        assert reading_csv.read_content_bytes("abc") == b"abc"
        # StringIO input
        assert reading_csv.read_content_bytes(io.StringIO("abc")) == b"abc"
        # Invalid object
        with pytest.raises(ValidationError, match="Invalid file object provided."):
            reading_csv.read_content_bytes(12345)

    def test_latin1_encoding_fallback(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        # Text with non-utf8 latin1 character
        csv_text = (
            "account_number,meter_serial_number,billing_period,reading_date,current_reading,remarks\n"
            f"{account.account_number},{meter.serial_number},2026-01,2026-01-15,15.000,Caf\xe9\n"
        )
        latin1_bytes = csv_text.encode("latin-1")
        batch = ReadingImportService.preview_import(
            io.BytesIO(latin1_bytes), "latin.csv", supervisor
        )
        assert batch.valid_rows_count == 1

    def test_decode_error_handling(self, supervisor):
        class BrokenBytes:
            def decode(self, encoding, *args, **kwargs):
                if encoding == "utf-8-sig":
                    raise UnicodeDecodeError("utf-8", b"", 0, 1, "bad")
                raise RuntimeError("Corrupted decoding")

        with pytest.raises(ValidationError, match="Unable to decode CSV file: Corrupted decoding"):
            reading_csv.parse_csv_content(BrokenBytes())

    def test_csv_without_data_rows_rejected(self, supervisor):
        header_only = (
            b"account_number,meter_serial_number,billing_period,reading_date,current_reading\n\n\n"
        )
        with pytest.raises(ValidationError, match="The uploaded CSV file contains no data rows."):
            ReadingImportService.preview_import(
                io.BytesIO(header_only), "empty_data.csv", supervisor
            )


@pytest.mark.django_db
class TestReadingImportRowValidation:
    def test_unknown_account_rejected(self, supervisor, sample_account_and_meter):
        _, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": "UNKNOWN-ACC",
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "15.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        assert batch.valid_rows_count == 0
        assert batch.error_rows_count == 1
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert "Account 'UNKNOWN-ACC' not found." in row.error_message

    def test_unknown_meter_rejected(self, supervisor, sample_account_and_meter):
        account, _ = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": "MTR-UNKNOWN",
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "15.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        assert batch.valid_rows_count == 0
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert "Meter 'MTR-UNKNOWN' not found." in row.error_message

    def test_inactive_meter_rejected(self, supervisor):
        account = WaterAccountFactory(account_number="ACC-INACTIVE")
        meter = MeterFactory(account=account, serial_number="MTR-INACTIVE", is_active=False)
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "15.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert "Meter 'MTR-INACTIVE' is inactive." in row.error_message

    def test_mismatched_meter_account_rejected(self, supervisor):
        acc1 = WaterAccountFactory(account_number="ACC-1")
        acc2 = WaterAccountFactory(account_number="ACC-2")
        meter1 = MeterFactory(account=acc1, serial_number="MTR-1", is_active=True)

        csv_file = create_csv_file(
            [
                {
                    "account_number": acc2.account_number,
                    "meter_serial_number": meter1.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "15.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert (
            f"Meter '{meter1.serial_number}' does not belong to account '{acc2.account_number}'."
            in row.error_message
        )

    def test_invalid_current_reading_number_rejected(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "not-a-number",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert (
            "Invalid current reading 'not-a-number'. Must be a valid number." in row.error_message
        )

    @pytest.mark.parametrize("cell", ["NaN", "sNaN", "nan", "Infinity", "inf", "-Infinity"])
    def test_non_finite_current_reading_rejected(
        self, supervisor, sample_account_and_meter, cell
    ):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": cell,
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        assert batch.status == ReadingImportBatch.Status.PREVIEWED
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert f"Invalid current reading '{cell}'." in row.error_message
        assert row.current_reading is None

    def test_non_finite_row_does_not_block_valid_rows(
        self, supervisor, sample_account_and_meter
    ):
        account, meter = sample_account_and_meter
        account2 = WaterAccountFactory(account_number="ACC-002", status="active")
        meter2 = MeterFactory(
            account=account2,
            serial_number="MTR-002",
            initial_reading=Decimal("10.000"),
            is_active=True,
        )
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "25.000",
                },
                {
                    "account_number": account2.account_number,
                    "meter_serial_number": meter2.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "NaN",
                },
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        assert batch.valid_rows_count == 1
        assert batch.error_rows_count == 1
        assert ReadingImportRow.objects.count() == 2

    @pytest.mark.parametrize("cell", ["10000000", "99999999.999", "1e400"])
    def test_over_max_digits_current_reading_rejected(
        self, supervisor, sample_account_and_meter, cell
    ):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": cell,
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert "exceeds the maximum" in row.error_message
        assert row.current_reading is None
        # An unreadable row would break every later read of the table.
        assert list(ReadingImportRow.objects.all()) == [row]

    def test_negative_current_reading_rejected(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "-5.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert "Current reading cannot be negative." in row.error_message

    def test_missing_individual_fields(self, supervisor):
        csv_file = create_csv_file(
            [
                {
                    "account_number": "",
                    "meter_serial_number": "",
                    "billing_period": "",
                    "reading_date": "",
                    "current_reading": "",
                    "remarks": "Field notes",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert "Account number is required." in row.error_message
        assert "Meter serial number is required." in row.error_message
        assert "Billing period is required." in row.error_message
        assert "Reading date is required." in row.error_message
        assert "Current reading is required." in row.error_message

    def test_invalid_billing_period_format_rejected(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-13",
                    "reading_date": "2026-01-15",
                    "current_reading": "15.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert row.error_message == (
            "Invalid billing period format '2026-13'. Expected YYYY-MM."
        )

    def test_ragged_row_missing_columns(self, supervisor, sample_account_and_meter):
        """Short rows lose only the absent columns; trailing extras are ignored."""
        account, meter = sample_account_and_meter
        csv_data = (
            "account_number,meter_serial_number,billing_period,reading_date,"
            "current_reading,remarks\n"
            f"{account.account_number},{meter.serial_number}\n"
            f"{account.account_number},{meter.serial_number},2026-02,2026-02-15,"
            "25.000,ok,extra\n"
        ).encode("utf-8")
        batch = ReadingImportService.preview_import(
            io.BytesIO(csv_data), "ragged.csv", supervisor
        )

        short, long = batch.rows.all()
        assert short.status == ReadingImportRow.Status.INVALID
        assert short.raw_data["billing_period"] == ""
        assert "Billing period is required." in short.error_message
        assert short.remarks == ""
        assert long.status == ReadingImportRow.Status.VALID
        assert long.raw_data["remarks"] == "ok"
        assert batch.valid_rows_count == 1

    def test_invalid_reading_date_format_rejected(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "invalid-date",
                    "current_reading": "15.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert "Invalid reading date 'invalid-date'. Expected YYYY-MM-DD." in row.error_message

    def test_future_reading_date_rejected(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2099-01-01",
                    "current_reading": "15.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert "Reading date cannot be in the future." in row.error_message

    def test_negative_consumption_rejected(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter  # initial_reading is 10.000
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "8.000",  # 8.000 < 10.000
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert "Negative consumption detected" in row.error_message

    def test_duplicate_account_period_in_same_file_rejected(
        self, supervisor, sample_account_and_meter
    ):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "15.000",
                },
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-16",
                    "current_reading": "20.000",
                },
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        assert batch.valid_rows_count == 1
        assert batch.error_rows_count == 1
        rows = list(batch.rows.all())
        assert rows[0].status == ReadingImportRow.Status.VALID
        assert rows[1].status == ReadingImportRow.Status.INVALID
        assert "Duplicate reading for account" in rows[1].error_message

    def test_already_imported_reading_in_db_rejected(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        # Existing reading in DB for 2026-01
        MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            status=MeterReading.Status.PENDING,
        )

        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "15.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert (
            f"Reading for account '{account.account_number}' and period '2026-01' already exists."
            in row.error_message
        )


@pytest.mark.django_db
class TestPreviousReadingAndConsumptionCalculation:
    def test_uses_meter_initial_reading_when_no_approved_reading(
        self, supervisor, sample_account_and_meter
    ):
        account, meter = sample_account_and_meter
        meter.initial_reading = Decimal("12.500")
        meter.save()

        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "25.500",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.VALID
        assert row.previous_reading == Decimal("12.500")
        assert row.consumption == Decimal("13.000")

    def test_uses_previous_approved_reading_when_present(
        self, supervisor, sample_account_and_meter
    ):
        account, meter = sample_account_and_meter
        # Prior approved reading
        MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2025-12",
            reading_date=date(2025, 12, 15),
            current_reading=Decimal("50.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("40.000"),
            status=MeterReading.Status.APPROVED,
        )

        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "75.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.VALID
        assert row.previous_reading == Decimal("50.000")
        assert row.consumption == Decimal("25.000")

    def test_ignores_unapproved_readings_for_previous_calculation(
        self, supervisor, sample_account_and_meter
    ):
        account, meter = sample_account_and_meter
        # Pending reading for 2025-12
        MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2025-12",
            reading_date=date(2025, 12, 15),
            current_reading=Decimal("50.000"),
            status=MeterReading.Status.PENDING,
        )

        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "30.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        row = batch.rows.first()
        # Because 2025-12 reading is only PENDING, previous reading falls back
        # to meter initial reading (10.000)
        assert row.previous_reading == meter.initial_reading
        assert row.consumption == Decimal("20.000")

    def test_abnormal_consumption_flagged(self, supervisor, sample_account_and_meter, settings):
        settings.ABNORMAL_CONSUMPTION_THRESHOLD = 50.0
        account, meter = sample_account_and_meter  # initial_reading = 10.000

        # Normal row (consumption = 20.000 <= 50.0)
        # Abnormal row (consumption = 80.000 > 50.0)
        account2 = WaterAccountFactory(account_number="ACC-002", status="active")
        meter2 = MeterFactory(
            account=account2,
            serial_number="MTR-002",
            initial_reading=Decimal("10.000"),
            is_active=True,
        )

        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "30.000",  # consumption 20
                },
                {
                    "account_number": account2.account_number,
                    "meter_serial_number": meter2.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "90.000",  # consumption 80
                },
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        rows = list(batch.rows.all())
        assert rows[0].is_abnormal is False
        assert rows[1].is_abnormal is True
        assert rows[1].status == ReadingImportRow.Status.VALID


@pytest.mark.django_db
class TestImportPreviewAndConfirmation:
    def test_preview_does_not_create_meter_readings(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "25.000",
                }
            ]
        )
        assert MeterReading.objects.count() == 0

        batch = ReadingImportService.preview_import(csv_file, "readings.csv", supervisor)

        assert batch.status == ReadingImportBatch.Status.PREVIEWED
        assert MeterReading.objects.count() == 0  # Zero meter readings created!

    def test_source_retention(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "25.000",
                    "remarks": "First import",
                }
            ]
        )
        batch = ReadingImportService.preview_import(
            csv_file, "jan_readings.csv", supervisor, notes="Route 1"
        )

        assert batch.original_filename == "jan_readings.csv"
        assert batch.uploader == supervisor
        assert batch.notes == "Route 1"
        assert batch.file is not None
        assert batch.total_rows == 1
        assert batch.valid_rows_count == 1
        assert batch.error_rows_count == 0

        row = batch.rows.first()
        assert row.row_number == 1
        assert row.raw_data["account_number"] == account.account_number
        assert row.raw_data["current_reading"] == "25.000"
        assert row.raw_data["remarks"] == "First import"

    def test_explicit_confirmation_creates_pending_readings(
        self, supervisor, sample_account_and_meter
    ):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "35.000",
                    "remarks": "Valid entry",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "readings.csv", supervisor)
        assert batch.status == ReadingImportBatch.Status.PREVIEWED

        readings = ReadingImportService.confirm_import(batch, supervisor)

        assert len(readings) == 1
        reading = readings[0]
        assert reading.status == MeterReading.Status.PENDING
        assert reading.account == account
        assert reading.meter == meter
        assert reading.billing_period == "2026-01"
        assert reading.current_reading == Decimal("35.000")
        assert reading.previous_reading == Decimal("10.000")
        assert reading.consumption == Decimal("25.000")
        assert reading.batch == batch
        assert reading.submitting_user == supervisor

        batch.refresh_from_db()
        assert batch.status == ReadingImportBatch.Status.CONFIRMED

        # AuditLog verified
        audit = AuditLog.objects.filter(
            target_type="billing.ReadingImportBatch", target_id=batch.pk
        ).first()
        assert audit is not None
        assert audit.actor == supervisor
        assert audit.action == "confirm_import"

    def test_invalid_rows_not_created_as_meter_readings(
        self, supervisor, sample_account_and_meter
    ):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "25.000",
                },
                {
                    "account_number": "UNKNOWN",
                    "meter_serial_number": "MTR-999",
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "25.000",
                },
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "mixed.csv", supervisor)
        assert batch.valid_rows_count == 1
        assert batch.error_rows_count == 1

        readings = ReadingImportService.confirm_import(batch, supervisor)
        assert len(readings) == 1
        assert MeterReading.objects.count() == 1

        # The invalid row remains traceable in import batch
        invalid_row = batch.rows.filter(status=ReadingImportRow.Status.INVALID).first()
        assert invalid_row is not None
        assert "Account 'UNKNOWN' not found." in invalid_row.error_message

    def test_reconfirming_batch_rejected(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "25.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "test.csv", supervisor)
        ReadingImportService.confirm_import(batch, supervisor)

        with pytest.raises(
            ValidationError, match="cannot be confirmed because it is already confirmed"
        ):
            ReadingImportService.confirm_import(batch, supervisor)

    def test_confirm_batch_with_zero_valid_rows_rejected(self, supervisor):
        csv_file = create_csv_file(
            [
                {
                    "account_number": "UNKNOWN",
                    "meter_serial_number": "MTR-UNKNOWN",
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "25.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "invalid.csv", supervisor)
        with pytest.raises(
            ValidationError, match="Cannot confirm an import batch with no valid rows"
        ):
            ReadingImportService.confirm_import(batch, supervisor)

    def test_confirmation_transactional_rollback(self, supervisor, sample_account_and_meter):
        account, meter = sample_account_and_meter
        csv_file = create_csv_file(
            [
                {
                    "account_number": account.account_number,
                    "meter_serial_number": meter.serial_number,
                    "billing_period": "2026-01",
                    "reading_date": "2026-01-15",
                    "current_reading": "25.000",
                }
            ]
        )
        batch = ReadingImportService.preview_import(csv_file, "rollback.csv", supervisor)

        # Simulate unexpected failure during save
        with patch.object(MeterReading, "save", side_effect=RuntimeError("Database disk failure")):
            with pytest.raises(RuntimeError, match="Database disk failure"):
                ReadingImportService.confirm_import(batch, supervisor)

        # Batch is NOT marked confirmed, and 0 MeterReadings exist
        batch.refresh_from_db()
        assert batch.status == ReadingImportBatch.Status.PREVIEWED
        assert MeterReading.objects.count() == 0
        assert AuditLog.objects.filter(target_type="billing.ReadingImportBatch").count() == 0


@pytest.mark.django_db
class TestValuesDictContract:
    def test_build_import_row_rejects_values_missing_required_keys(self, supervisor):
        from apps.billing.imports.reading_rows import build_import_row
        from apps.billing.tests.factories import ReadingImportBatchFactory

        batch = ReadingImportBatchFactory.build(uploader=supervisor)
        values = {
            "account_number": "ACC-001",
            "meter_serial_number": "MTR-001",
            "reading_date": "2026-01-15",
            "current_reading": "15.000",
            "remarks": "",
        }
        with pytest.raises(ValidationError, match="missing required fields"):
            build_import_row(
                batch=batch,
                row_number=1,
                raw_data={},
                values=values,
                seen_account_periods=set(),
                abnormal_threshold=Decimal("50.0"),
            )

    def test_extract_row_values_contains_all_canonical_keys(self):
        from apps.billing.imports.reading_csv import (
            REQUIRED_HEADERS,
            extract_row,
            parse_csv_content,
        )

        content = (
            b"account_number,meter_serial_number,billing_period,"
            b"reading_date,current_reading,remarks\n"
            b"ACC-001,MTR-001,2026-01,2026-01-15,15.000,ok\n"
        )
        reader, header_map, field_to_col, remarks_col = parse_csv_content(content)
        _, values = extract_row(next(reader), header_map, field_to_col, remarks_col)
        assert set(values) == set(REQUIRED_HEADERS) | {"remarks"}

        _, ragged = extract_row(["ACC-001", "MTR-001"], header_map, field_to_col, remarks_col)
        assert set(ragged) == set(REQUIRED_HEADERS) | {"remarks"}
        assert ragged["billing_period"] == ""
