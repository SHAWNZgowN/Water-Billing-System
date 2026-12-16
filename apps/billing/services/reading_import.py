"""Import orchestration for CSV meter-reading batches.

Owns upload limits, permission gates, transaction boundaries, batch/row
persistence, confirmation, and audit logging. CSV decoding and row extraction
live in :mod:`apps.billing.imports.reading_csv`; per-row domain validation lives
in :mod:`apps.billing.imports.reading_rows`.
"""

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction

from ..imports.reading_csv import extract_row, parse_csv_content, read_content_bytes
from ..imports.reading_csv import (
    validate_file_metadata as validate_csv_file_metadata,
)
from ..imports.reading_rows import build_import_row
from ..models import (
    AuditLog,
    Meter,
    MeterReading,
    ReadingImportBatch,
    ReadingImportRow,
    WaterAccount,
)
from ..permissions import is_supervisor_or_admin
from .reading_evaluation import (
    evaluate_account_meter_eligibility,
    evaluate_consumption,
    get_abnormal_threshold,
    has_active_reading_for_period,
    previous_approved_reading_for,
)


class ReadingImportService:
    """Service layer for CSV meter-reading import, preview, and confirmation."""

    @classmethod
    @transaction.atomic
    def preview_import(
        cls,
        file,
        original_filename: str,
        uploader,
        notes: str = "",
        check_permission: bool = True,
    ) -> ReadingImportBatch:
        """Parse and validate CSV rows without creating MeterReadings.

        Saves ReadingImportBatch and ReadingImportRow records.
        """
        if check_permission and not is_supervisor_or_admin(uploader):
            raise PermissionDenied(
                "Only supervisors or administrators can upload reading imports."
            )

        max_size = getattr(settings, "METER_READING_CSV_MAX_SIZE", 5 * 1024 * 1024)
        content_bytes = read_content_bytes(file, max_size=max_size)
        validate_csv_file_metadata(
            content_bytes,
            original_filename,
            max_size=max_size,
        )
        reader, header_map, field_to_col, remarks_col = parse_csv_content(content_bytes)

        batch = ReadingImportBatch(
            original_filename=original_filename,
            uploader=uploader,
            notes=notes,
            status=ReadingImportBatch.Status.PREVIEWED,
        )
        batch.file.save(original_filename, ContentFile(content_bytes), save=False)
        batch.save()

        row_objects = []
        seen_account_periods = set()
        total_rows = 0
        valid_rows_count = 0
        error_rows_count = 0

        abnormal_threshold = get_abnormal_threshold()

        for row_values in reader:
            if not any(val.strip() for val in row_values):
                continue

            total_rows += 1
            raw_data, values = extract_row(row_values, header_map, field_to_col, remarks_col)
            row = build_import_row(
                batch=batch,
                row_number=total_rows,
                raw_data=raw_data,
                values=values,
                seen_account_periods=seen_account_periods,
                abnormal_threshold=abnormal_threshold,
            )
            row_objects.append(row)
            if row.status == ReadingImportRow.Status.VALID:
                valid_rows_count += 1
            else:
                error_rows_count += 1

        if total_rows == 0:
            raise ValidationError("The uploaded CSV file contains no data rows.")

        ReadingImportRow.objects.bulk_create(row_objects)
        batch.total_rows = total_rows
        batch.valid_rows_count = valid_rows_count
        batch.error_rows_count = error_rows_count
        batch.save(update_fields=["total_rows", "valid_rows_count", "error_rows_count"])

        return batch

    @classmethod
    @transaction.atomic
    def confirm_import(
        cls, batch: ReadingImportBatch, user, check_permission: bool = True
    ) -> list[MeterReading]:
        """Explicitly and transactionally convert valid preview rows into Pending MeterReadings."""
        if check_permission and not is_supervisor_or_admin(user):
            raise PermissionDenied("Only supervisors or administrators can confirm imports.")

        batch = ReadingImportBatch.objects.select_for_update().get(pk=batch.pk)

        if batch.status != ReadingImportBatch.Status.PREVIEWED:
            raise ValidationError(
                f"Batch #{batch.pk} cannot be confirmed because it is already {batch.status}."
            )

        if batch.valid_rows_count == 0:
            raise ValidationError("Cannot confirm an import batch with no valid rows.")

        valid_rows = list(
            batch.rows.filter(status=ReadingImportRow.Status.VALID).order_by("row_number")
        )
        if not valid_rows:
            raise ValidationError("No valid rows found to import.")

        # Lock accounts and meters deterministically to prevent concurrent state
        # drift or deadlocks while re-verifying eligibility and prior baselines.
        account_numbers = sorted({row.account_number for row in valid_rows})
        meter_serials = sorted({row.meter_serial_number for row in valid_rows})
        accounts_by_number = {
            acct.account_number: acct
            for acct in WaterAccount.objects.select_for_update()
            .filter(account_number__in=account_numbers)
            .order_by("pk")
        }
        meters_by_serial = {
            mtr.serial_number: mtr
            for mtr in Meter.objects.select_for_update()
            .filter(serial_number__in=meter_serials)
            .order_by("pk")
        }

        abnormal_threshold = get_abnormal_threshold()
        created_readings = []
        for row in valid_rows:
            account = accounts_by_number.get(row.account_number)
            if account is None:
                raise ValidationError(
                    f"Row #{row.row_number}: Account '{row.account_number}' not found."
                )
            meter = meters_by_serial.get(row.meter_serial_number)
            if meter is None:
                raise ValidationError(
                    f"Row #{row.row_number}: Meter '{row.meter_serial_number}' not found."
                )

            eligibility_errors = evaluate_account_meter_eligibility(account, meter)
            if eligibility_errors:
                raise ValidationError(
                    f"Row #{row.row_number}: {'; '.join(eligibility_errors.values())}"
                )

            if has_active_reading_for_period(account, row.billing_period):
                raise ValidationError(
                    f"Row #{row.row_number}: Reading for account '{account.account_number}' "
                    f"and period '{row.billing_period}' already exists."
                )

            previous_reading = previous_approved_reading_for(
                account.id, meter.id, row.billing_period, meter.initial_reading
            )
            consumption, is_abnormal = evaluate_consumption(
                row.current_reading, previous_reading, abnormal_threshold=abnormal_threshold
            )

            reading = MeterReading(
                account=account,
                meter=meter,
                billing_period=row.billing_period,
                reading_date=row.reading_date,
                current_reading=row.current_reading,
                previous_reading=previous_reading,
                consumption=consumption,
                remarks=row.remarks,
                submitting_user=batch.uploader,
                batch=batch,
                is_abnormal=is_abnormal,
                status=MeterReading.Status.PENDING,
            )
            try:
                with transaction.atomic():
                    reading.save()
            except IntegrityError as exc:
                raise ValidationError(
                    f"Row #{row.row_number}: Reading for account '{account.account_number}' "
                    f"and period '{row.billing_period}' already exists."
                ) from exc
            created_readings.append(reading)

        batch.status = ReadingImportBatch.Status.CONFIRMED
        batch.save(update_fields=["status"])

        AuditLog.objects.create(
            actor=user,
            action="confirm_import",
            target_type="billing.ReadingImportBatch",
            target_id=batch.pk,
            reason=(
                f"Confirmed import batch #{batch.pk} ({len(created_readings)} readings created)."
            ),
            new_snapshot={
                "batch_id": batch.pk,
                "filename": batch.original_filename,
                "total_rows": batch.total_rows,
                "valid_rows": batch.valid_rows_count,
                "readings_created": len(created_readings),
                "confirmed_by": user.username,
            },
        )

        return created_readings
