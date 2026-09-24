from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.base import ContentFile

from apps.billing.models import ReadingImportBatch, ReadingImportRow


def provision_import_batch_examples(
    staff_users: dict[str, User], stdout=None
) -> ReadingImportBatch:
    """Create previewed import batch with valid, abnormal, duplicate, and error rows."""
    supervisor = staff_users["supervisor"]
    filename = "demo_reading_import_exceptions.csv"

    batch = ReadingImportBatch.objects.filter(original_filename=filename).first()
    if batch:
        return batch

    csv_lines = [
        "account_number,meter_serial_number,billing_period,reading_date,current_reading,remarks",
        "ACC-2026-0001,MTR-2026-0001,2026-10,2026-10-18,175.000,Normal reading for October",
        "ACC-2026-0002,MTR-2026-0002,2026-10,2026-10-18,950.000,Abnormal spike usage reading",
        "ACC-2026-0001,MTR-2026-0001,2026-10,2026-10-18,175.000,Duplicate row in same batch",
        "ACC-2026-0003,MTR-2026-0003,2026-10,2026-10-18,10.000,Negative consumption reading",
        "ACC-2026-9999,MTR-2026-9999,2026-10,2026-10-18,120.000,Non-existent account",
        "ACC-2026-0004,MTR-WRONG-9999,2026-10,2026-10-18,130.000,Wrong meter for account",
    ]
    csv_content = "\n".join(csv_lines) + "\n"

    batch = ReadingImportBatch(
        original_filename=filename,
        uploader=supervisor,
        notes="Sample demo CSV batch with valid, abnormal, duplicate, and invalid rows.",
        status=ReadingImportBatch.Status.PREVIEWED,
        total_rows=6,
        valid_rows_count=2,
        error_rows_count=4,
    )
    batch.file.save(filename, ContentFile(csv_content.encode("utf-8")), save=False)
    batch.save()

    rows = [
        ReadingImportRow(
            batch=batch,
            row_number=1,
            status=ReadingImportRow.Status.VALID,
            account_number="ACC-2026-0001",
            meter_serial_number="MTR-2026-0001",
            billing_period="2026-10",
            reading_date=date(2026, 10, 18),
            current_reading=Decimal("175.000"),
            previous_reading=Decimal("158.500"),
            consumption=Decimal("16.500"),
            is_abnormal=False,
            remarks="Normal reading for October cycle",
            raw_data={"account_number": "ACC-2026-0001", "current_reading": "175.000"},
        ),
        ReadingImportRow(
            batch=batch,
            row_number=2,
            status=ReadingImportRow.Status.VALID,
            account_number="ACC-2026-0002",
            meter_serial_number="MTR-2026-0002",
            billing_period="2026-10",
            reading_date=date(2026, 10, 18),
            current_reading=Decimal("950.000"),
            previous_reading=Decimal("415.000"),
            consumption=Decimal("535.000"),
            is_abnormal=True,
            remarks="Abnormal spike consumption reading",
            raw_data={"account_number": "ACC-2026-0002", "current_reading": "950.000"},
        ),
        ReadingImportRow(
            batch=batch,
            row_number=3,
            status=ReadingImportRow.Status.INVALID,
            error_message=(
                "Duplicate reading for account 'ACC-2026-0001' and period '2026-10' in file."
            ),
            account_number="ACC-2026-0001",
            meter_serial_number="MTR-2026-0001",
            billing_period="2026-10",
            reading_date=date(2026, 10, 18),
            current_reading=Decimal("175.000"),
            remarks="Duplicate row in same batch",
            raw_data={"account_number": "ACC-2026-0001", "current_reading": "175.000"},
        ),
        ReadingImportRow(
            batch=batch,
            row_number=4,
            status=ReadingImportRow.Status.INVALID,
            error_message=(
                "Negative consumption: current (10.000) is less than previous (160.000)."
            ),
            account_number="ACC-2026-0003",
            meter_serial_number="MTR-2026-0003",
            billing_period="2026-10",
            reading_date=date(2026, 10, 18),
            current_reading=Decimal("10.000"),
            previous_reading=Decimal("160.000"),
            remarks="Negative consumption vs prior reading",
            raw_data={"account_number": "ACC-2026-0003", "current_reading": "10.000"},
        ),
        ReadingImportRow(
            batch=batch,
            row_number=5,
            status=ReadingImportRow.Status.INVALID,
            error_message="Account 'ACC-2026-9999' not found.",
            account_number="ACC-2026-9999",
            meter_serial_number="MTR-2026-9999",
            billing_period="2026-10",
            reading_date=date(2026, 10, 18),
            current_reading=Decimal("120.000"),
            remarks="Non-existent account",
            raw_data={"account_number": "ACC-2026-9999", "current_reading": "120.000"},
        ),
        ReadingImportRow(
            batch=batch,
            row_number=6,
            status=ReadingImportRow.Status.INVALID,
            error_message="Meter 'MTR-WRONG-9999' not found.",
            account_number="ACC-2026-0004",
            meter_serial_number="MTR-WRONG-9999",
            billing_period="2026-10",
            reading_date=date(2026, 10, 18),
            current_reading=Decimal("130.000"),
            remarks="Meter does not belong to account",
            raw_data={"account_number": "ACC-2026-0004", "current_reading": "130.000"},
        ),
    ]
    ReadingImportRow.objects.bulk_create(rows)
    return batch
