"""Import orchestration for CSV meter-reading batches.

Owns upload limits, permission gates, transaction boundaries, batch/row
persistence, confirmation, and audit logging. CSV decoding and row extraction
live in :mod:`apps.billing.imports.reading_csv`; per-row domain validation lives
in :mod:`apps.billing.imports.reading_rows`.
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction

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

        content_bytes = read_content_bytes(file)
        validate_csv_file_metadata(
            content_bytes,
            original_filename,
            max_size=getattr(settings, "METER_READING_CSV_MAX_SIZE", 5 * 1024 * 1024),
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

        abnormal_threshold = Decimal(
            str(getattr(settings, "ABNORMAL_CONSUMPTION_THRESHOLD", 50.0))
        )

        for row_values in reader:
            if not any(val.strip() for val in row_values):
                continue

            total_rows += 1
            raw_data, values = extract_row(
                row_values, header_map, field_to_col, remarks_col
            )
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

        created_readings = []
        for row in valid_rows:
            account = WaterAccount.objects.get(account_number=row.account_number)
            meter = Meter.objects.get(serial_number=row.meter_serial_number)

            reading = MeterReading(
                account=account,
                meter=meter,
                billing_period=row.billing_period,
                reading_date=row.reading_date,
                current_reading=row.current_reading,
                previous_reading=row.previous_reading,
                consumption=row.consumption,
                remarks=row.remarks,
                submitting_user=batch.uploader,
                batch=batch,
                is_abnormal=row.is_abnormal,
                status=MeterReading.Status.PENDING,
            )
            reading.save()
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

