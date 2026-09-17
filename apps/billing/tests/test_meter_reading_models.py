"""Unit tests for ReadingImportBatch, ReadingImportRow, and MeterReading models."""

from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from apps.billing.models import (
    MeterReading,
    ReadingImportBatch,
    ReadingImportRow,
)
from apps.billing.tests.factories import (
    MeterFactory,
    MeterReadingFactory,
    ReadingImportBatchFactory,
    ReadingImportRowFactory,
    SupervisorUserFactory,
    WaterAccountFactory,
)


@pytest.mark.django_db
class TestReadingImportBatchModel:
    def test_create_batch(self):
        batch = ReadingImportBatchFactory(
            original_filename="january_readings.csv",
            total_rows=10,
            valid_rows_count=8,
            error_rows_count=2,
        )
        assert batch.pk is not None
        assert batch.status == ReadingImportBatch.Status.PREVIEWED
        assert batch.is_previewed is True
        assert batch.is_confirmed is False
        assert "january_readings.csv" in str(batch)

    def test_status_transitions(self):
        batch = ReadingImportBatchFactory(status=ReadingImportBatch.Status.CONFIRMED)
        assert batch.is_confirmed is True
        assert batch.is_previewed is False

    def test_queryset_methods(self):
        b1 = ReadingImportBatchFactory(status=ReadingImportBatch.Status.PREVIEWED)
        b2 = ReadingImportBatchFactory(status=ReadingImportBatch.Status.CONFIRMED)
        b3 = ReadingImportBatchFactory(status=ReadingImportBatch.Status.FAILED)

        assert b1 in ReadingImportBatch.objects.previewed()
        assert b2 not in ReadingImportBatch.objects.previewed()
        assert b2 in ReadingImportBatch.objects.confirmed()
        assert b3 in ReadingImportBatch.objects.failed()


@pytest.mark.django_db
class TestReadingImportRowModel:
    def test_create_row(self):
        batch = ReadingImportBatchFactory()
        row = ReadingImportRowFactory(
            batch=batch,
            row_number=1,
            account_number="ACC00001",
            meter_serial_number="SN000001",
            billing_period="2026-01",
            current_reading=Decimal("25.500"),
            consumption=Decimal("10.000"),
            status=ReadingImportRow.Status.VALID,
        )
        assert row.pk is not None
        assert row.status == ReadingImportRow.Status.VALID
        assert row.error_message == ""
        assert str(row) == f"Batch #{batch.pk} Row #1 (valid)"

    def test_invalid_row(self):
        row = ReadingImportRowFactory(
            status=ReadingImportRow.Status.INVALID,
            error_message="Meter not found.",
        )
        assert row.status == ReadingImportRow.Status.INVALID
        assert "Meter not found." in row.error_message

    def test_queryset_methods(self):
        batch = ReadingImportBatchFactory()
        r1 = ReadingImportRowFactory(batch=batch, status=ReadingImportRow.Status.VALID)
        r2 = ReadingImportRowFactory(batch=batch, status=ReadingImportRow.Status.INVALID)

        assert r1 in batch.rows.valid()
        assert r2 not in batch.rows.valid()
        assert r2 in batch.rows.invalid()


@pytest.mark.django_db
class TestMeterReadingModel:
    def test_create_valid_reading(self):
        account = WaterAccountFactory(status="active")
        meter = MeterFactory(account=account, is_active=True, initial_reading=Decimal("10.000"))
        supervisor = SupervisorUserFactory()

        reading = MeterReading(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("25.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("15.000"),
            remarks="Normal reading",
            submitting_user=supervisor,
            status=MeterReading.Status.PENDING,
        )
        reading.full_clean()
        reading.save()

        assert reading.pk is not None
        assert reading.is_billable is False
        assert reading.status == MeterReading.Status.PENDING
        assert str(reading) == f"{account.account_number} (2026-01): 25.000 m³ [pending]"

    def test_is_billable_only_when_approved(self):
        reading = MeterReadingFactory(status=MeterReading.Status.PENDING)
        assert reading.is_billable is False

        reading.status = MeterReading.Status.HELD
        assert reading.is_billable is False

        reading.status = MeterReading.Status.REJECTED
        assert reading.is_billable is False

        reading.status = MeterReading.Status.APPROVED
        assert reading.is_billable is True

    def test_invalid_billing_period_format(self):
        reading = MeterReadingFactory.build(billing_period="2026/01")
        with pytest.raises(ValidationError) as exc:
            reading.full_clean()
        assert "billing_period" in exc.value.message_dict

        reading2 = MeterReadingFactory.build(billing_period="2026-13")
        with pytest.raises(ValidationError) as exc:
            reading2.full_clean()
        assert "billing_period" in exc.value.message_dict

    def test_negative_current_reading_rejected(self):
        reading = MeterReadingFactory.build(current_reading=Decimal("-5.000"))
        with pytest.raises(ValidationError) as exc:
            reading.full_clean()
        assert "current_reading" in exc.value.message_dict

    def test_negative_consumption_rejected(self):
        reading = MeterReadingFactory.build(consumption=Decimal("-1.000"))
        with pytest.raises(ValidationError) as exc:
            reading.full_clean()
        assert "consumption" in exc.value.message_dict

    def test_mismatched_meter_account_rejected(self):
        acc1 = WaterAccountFactory()
        acc2 = WaterAccountFactory()
        meter_for_acc1 = MeterFactory(account=acc1)

        reading = MeterReadingFactory.build(account=acc2, meter=meter_for_acc1)
        with pytest.raises(ValidationError) as exc:
            reading.full_clean()
        assert "meter" in exc.value.message_dict

    def test_rejection_requires_reason(self):
        reading = MeterReadingFactory.build(
            status=MeterReading.Status.REJECTED,
            rejection_reason="",
        )
        with pytest.raises(ValidationError) as exc:
            reading.full_clean()
        assert "rejection_reason" in exc.value.message_dict

    def test_unique_account_and_period(self):
        account = WaterAccountFactory()
        meter = MeterFactory(account=account)
        MeterReadingFactory(account=account, meter=meter, billing_period="2026-01")

        with pytest.raises((IntegrityError, ValidationError)):
            reading2 = MeterReadingFactory.build(
                account=account, meter=meter, billing_period="2026-01"
            )
            reading2.save()

    def test_original_imported_values_immutable(self):
        reading = MeterReadingFactory(
            current_reading=Decimal("20.000"),
            consumption=Decimal("10.000"),
        )
        # Attempt to change current reading
        reading.current_reading = Decimal("30.000")
        with pytest.raises(
            ValidationError, match="Original imported reading values cannot be modified."
        ):
            reading.save()

    def test_terminal_states_immutable(self):
        reading = MeterReadingFactory(
            status=MeterReading.Status.REJECTED,
            rejection_reason="Faulty meter",
        )
        reading.status = MeterReading.Status.PENDING
        with pytest.raises(
            ValidationError, match="Rejected readings cannot transition to another status."
        ):
            reading.save()

        reading2 = MeterReadingFactory(status=MeterReading.Status.APPROVED)
        reading2.status = MeterReading.Status.PENDING
        with pytest.raises(
            ValidationError, match="Approved readings cannot transition to another status."
        ):
            reading2.save()

    def test_queryset_filters(self):
        r_pending = MeterReadingFactory(
            status=MeterReading.Status.PENDING, billing_period="2026-01"
        )
        r_approved = MeterReadingFactory(
            status=MeterReading.Status.APPROVED, billing_period="2026-01"
        )
        r_held = MeterReadingFactory(status=MeterReading.Status.HELD, billing_period="2026-02")
        r_rejected = MeterReadingFactory(
            status=MeterReading.Status.REJECTED,
            rejection_reason="Unreadable",
            billing_period="2026-02",
        )
        r_abnormal = MeterReadingFactory(is_abnormal=True)

        assert r_pending in MeterReading.objects.pending()
        assert r_approved in MeterReading.objects.approved()
        assert r_held in MeterReading.objects.held()
        assert r_rejected in MeterReading.objects.rejected()
        assert r_abnormal in MeterReading.objects.abnormal()
        assert r_pending in MeterReading.objects.for_period("2026-01")
        assert r_held in MeterReading.objects.for_period("2026-02")

    def test_for_batch_queryset(self):
        batch1 = ReadingImportBatchFactory()
        batch2 = ReadingImportBatchFactory()
        r1 = MeterReadingFactory(batch=batch1)
        r2 = MeterReadingFactory(batch=batch2)

        assert r1 in MeterReading.objects.for_batch(batch1)
        assert r2 not in MeterReading.objects.for_batch(batch1)
