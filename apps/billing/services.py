import csv
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from .models import (
    AccountClassification,
    AuditLog,
    Customer,
    Meter,
    MeterReading,
    ReadingImportBatch,
    ReadingImportRow,
    WaterAccount,
)
from .permissions import is_supervisor_or_admin


class MeterService:
    """Service layer for meter lifecycle and business rules."""

    @staticmethod
    def validate_one_active_meter(account: WaterAccount, exclude_pk: Optional[int] = None) -> None:
        """Validate that an account has at most one active meter."""
        qs = Meter.objects.filter(account=account, is_active=True)
        if exclude_pk is not None:
            qs = qs.exclude(pk=exclude_pk)
        if qs.exists():
            raise ValidationError(
                "This account already has an active meter. "
                "Retire the existing meter before activating another."
            )

    @classmethod
    @transaction.atomic
    def install_meter(
        cls,
        account: WaterAccount,
        serial_number: str,
        size: str,
        installation_date: date,
        initial_reading: float = 0,
    ) -> Meter:
        """Install a new active meter on a water account."""
        cls.validate_one_active_meter(account)
        meter = Meter(
            account=account,
            serial_number=serial_number,
            size=size,
            installation_date=installation_date,
            initial_reading=initial_reading,
            is_active=True,
        )
        meter.full_clean()
        meter.save()
        return meter

    @staticmethod
    @transaction.atomic
    def retire_meter(
        meter: Meter,
        retired_at: Optional[date] = None,
        reason: str = "",
    ) -> Meter:
        """Retire an active meter."""
        retirement_date = retired_at or date.today()
        meter.is_active = False
        meter.retired_at = retirement_date
        meter.retirement_reason = reason
        meter.full_clean()
        meter.save()
        return meter


class WaterAccountService:
    """Service layer for water account lifecycle and state transitions."""

    @staticmethod
    @transaction.atomic
    def create_account(
        account_number: str,
        customer: Customer,
        classification: AccountClassification,
        address: str,
        barangay: str,
        status: str = WaterAccount.Status.PENDING,
    ) -> WaterAccount:
        """Create a water account for a customer."""
        account = WaterAccount(
            account_number=account_number,
            customer=customer,
            classification=classification,
            address=address,
            barangay=barangay,
            status=status,
        )
        account.full_clean()
        account.save()
        return account

    @staticmethod
    @transaction.atomic
    def update_status(account: WaterAccount, new_status: str) -> WaterAccount:
        """Transition account lifecycle status."""
        account.status = new_status
        account.full_clean()
        account.save(update_fields=["status", "updated_at"])
        return account

    @classmethod
    def activate(cls, account: WaterAccount) -> WaterAccount:
        return cls.update_status(account, WaterAccount.Status.ACTIVE)

    @classmethod
    def disconnect(cls, account: WaterAccount) -> WaterAccount:
        return cls.update_status(account, WaterAccount.Status.DISCONNECTED)

    @classmethod
    def close(cls, account: WaterAccount) -> WaterAccount:
        return cls.update_status(account, WaterAccount.Status.CLOSED)


class CustomerService:
    """Service layer for customer record management."""

    @staticmethod
    @transaction.atomic
    def create_customer(
        first_name: str = "",
        last_name: str = "",
        organization_name: str = "",
        middle_name: str = "",
        phone: str = "",
        email: str = "",
        address: str = "",
        notes: str = "",
    ) -> Customer:
        """Create a customer record."""
        customer = Customer(
            first_name=first_name,
            last_name=last_name,
            organization_name=organization_name,
            middle_name=middle_name,
            phone=phone,
            email=email,
            address=address,
            notes=notes,
        )
        customer.full_clean()
        customer.save()
        return customer


class ReadingImportService:
    """Service layer for CSV meter-reading import, preview, validation, and confirmation."""

    REQUIRED_HEADERS = {
        "account_number": ["account_number", "account", "account_no"],
        "meter_serial_number": [
            "meter_serial_number",
            "meter_serial",
            "meter_number",
            "serial_number",
        ],
        "billing_period": ["billing_period", "period"],
        "reading_date": ["reading_date", "date"],
        "current_reading": ["current_reading", "reading"],
    }

    @staticmethod
    def _read_content_bytes(file) -> bytes:
        """Extract bytes from various file representations."""
        if isinstance(file, bytes):
            return file
        if isinstance(file, str):
            return file.encode("utf-8")
        if hasattr(file, "read"):
            content = file.read()
            if isinstance(content, str):
                return content.encode("utf-8")
            return content
        raise ValidationError("Invalid file object provided.")

    @classmethod
    def validate_file_metadata(cls, content_bytes: bytes, original_filename: str) -> None:
        """Validate file extension, size, and non-emptiness at trust boundary."""
        if not original_filename or not original_filename.lower().endswith(".csv"):
            raise ValidationError("Only CSV files (.csv) are supported.")

        if not content_bytes or not content_bytes.strip():
            raise ValidationError("The uploaded CSV file is empty.")

        max_size = getattr(settings, "METER_READING_CSV_MAX_SIZE", 5 * 1024 * 1024)
        if len(content_bytes) > max_size:
            raise ValidationError(
                f"File size ({len(content_bytes)} bytes) exceeds limit of {max_size} bytes."
            )

    @classmethod
    def parse_csv_content(cls, content_bytes: bytes):
        """Decode content and parse CSV header mapping."""
        try:
            decoded_text = content_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                decoded_text = content_bytes.decode("latin-1")
            except Exception as exc:
                raise ValidationError(f"Unable to decode CSV file: {exc}")

        lines = decoded_text.splitlines()
        if not lines:
            raise ValidationError("The uploaded CSV file contains no content.")

        reader = csv.reader(lines)
        try:
            raw_headers = next(reader)
        except StopIteration:
            raise ValidationError("The uploaded CSV file is empty.")

        header_map = {}
        for idx, header in enumerate(raw_headers):
            normalized = header.strip().lower().replace(" ", "_").replace("-", "_")
            header_map[idx] = normalized

        field_to_col = {}
        missing = []
        for canon, aliases in cls.REQUIRED_HEADERS.items():
            found_col = None
            for idx, norm_name in header_map.items():
                if norm_name in aliases:
                    found_col = idx
                    break
            if found_col is not None:
                field_to_col[canon] = found_col
            else:
                missing.append(canon)

        if missing:
            raise ValidationError(f"Missing required CSV headers: {', '.join(missing)}.")

        remarks_col = None
        for idx, norm_name in header_map.items():
            if norm_name in ["remarks", "remark", "notes"]:
                remarks_col = idx
                break

        return reader, header_map, field_to_col, remarks_col

    @classmethod
    @transaction.atomic
    def preview_import(
        cls,
        file,
        original_filename: str,
        uploader,
        notes: str = "",
    ) -> ReadingImportBatch:
        """Parse and validate CSV rows without creating MeterReadings.

        Saves ReadingImportBatch and ReadingImportRow records.
        """
        if not is_supervisor_or_admin(uploader):
            raise PermissionDenied(
                "Only supervisors or administrators can upload reading imports."
            )

        content_bytes = cls._read_content_bytes(file)
        cls.validate_file_metadata(content_bytes, original_filename)
        reader, header_map, field_to_col, remarks_col = cls.parse_csv_content(content_bytes)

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
            raw_data = {
                header_map.get(col_idx, f"col_{col_idx}"): (
                    row_values[col_idx] if col_idx < len(row_values) else ""
                )
                for col_idx in range(len(header_map))
            }

            def get_val(canon):
                col_idx = field_to_col.get(canon)
                if col_idx is not None and col_idx < len(row_values):
                    return row_values[col_idx].strip()
                return ""

            acc_no = get_val("account_number")
            meter_sn = get_val("meter_serial_number")
            period = get_val("billing_period")
            date_str = get_val("reading_date")
            current_str = get_val("current_reading")
            row_remarks = ""
            if remarks_col is not None and remarks_col < len(row_values):
                row_remarks = row_values[remarks_col].strip()

            errors = []

            if not acc_no:
                errors.append("Account number is required.")
            if not meter_sn:
                errors.append("Meter serial number is required.")
            if not period:
                errors.append("Billing period is required.")
            if not date_str:
                errors.append("Reading date is required.")
            if not current_str:
                errors.append("Current reading is required.")

            # Period format YYYY-MM
            if period and not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", period):
                errors.append(f"Invalid billing period format '{period}'. Expected YYYY-MM.")

            # Reading date format YYYY-MM-DD and not future
            parsed_date = None
            if date_str:
                try:
                    parsed_date = datetime.strptime(date_str, "%Y-%m-%d").date()
                    if parsed_date > date.today():
                        errors.append("Reading date cannot be in the future.")
                except ValueError:
                    errors.append(f"Invalid reading date '{date_str}'. Expected YYYY-MM-DD.")

            # Current reading numeric and non-negative
            parsed_current = None
            if current_str:
                try:
                    parsed_current = Decimal(current_str)
                    if parsed_current < Decimal("0"):
                        errors.append("Current reading cannot be negative.")
                except (InvalidOperation, TypeError):
                    errors.append(
                        f"Invalid current reading '{current_str}'. Must be a valid number."
                    )

            # Duplicate account/period within CSV
            if acc_no and period:
                pair = (acc_no, period)
                if pair in seen_account_periods:
                    errors.append(
                        f"Duplicate reading for account '{acc_no}' and period '{period}' "
                        "in import file."
                    )
                else:
                    seen_account_periods.add(pair)

            # Account lookup
            account = None
            if acc_no:
                try:
                    account = WaterAccount.objects.select_related("customer").get(
                        account_number=acc_no
                    )
                except WaterAccount.DoesNotExist:
                    errors.append(f"Account '{acc_no}' not found.")

            # Meter lookup
            meter = None
            if meter_sn:
                try:
                    meter = Meter.objects.select_related("account").get(serial_number=meter_sn)
                    if not meter.is_active:
                        errors.append(f"Meter '{meter_sn}' is inactive.")
                    if account and meter.account_id != account.id:
                        errors.append(f"Meter '{meter_sn}' does not belong to account '{acc_no}'.")
                except Meter.DoesNotExist:
                    errors.append(f"Meter '{meter_sn}' not found.")

            # Existing reading in DB
            if account and period:
                if MeterReading.objects.filter(account=account, billing_period=period).exists():
                    errors.append(
                        f"Reading for account '{acc_no}' and period '{period}' already exists."
                    )

            # Previous reading and consumption
            prev_reading = None
            consumption = None
            is_abnormal = False
            if account and meter and parsed_current is not None and not errors:
                prev_approved = (
                    MeterReading.objects.filter(
                        account=account,
                        meter=meter,
                        status=MeterReading.Status.APPROVED,
                    )
                    .order_by("-reading_date", "-billing_period")
                    .first()
                )
                if prev_approved:
                    prev_reading = prev_approved.current_reading
                else:
                    prev_reading = meter.initial_reading

                consumption = parsed_current - prev_reading
                if consumption < Decimal("0"):
                    errors.append(
                        f"Negative consumption detected: current reading ({parsed_current}) "
                        f"is less than previous reading ({prev_reading})."
                    )
                else:
                    if consumption > abnormal_threshold:
                        is_abnormal = True

            if errors:
                error_rows_count += 1
                row_status = ReadingImportRow.Status.INVALID
                error_msg = "; ".join(errors)
            else:
                valid_rows_count += 1
                row_status = ReadingImportRow.Status.VALID
                error_msg = ""

            row_obj = ReadingImportRow(
                batch=batch,
                row_number=total_rows,
                raw_data=raw_data,
                status=row_status,
                error_message=error_msg,
                account_number=acc_no,
                meter_serial_number=meter_sn,
                billing_period=period,
                reading_date=parsed_date,
                current_reading=parsed_current,
                previous_reading=prev_reading,
                consumption=consumption,
                is_abnormal=is_abnormal,
                remarks=row_remarks,
            )
            row_objects.append(row_obj)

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
    def confirm_import(cls, batch: ReadingImportBatch, user) -> list[MeterReading]:
        """Explicitly and transactionally convert valid preview rows into Pending MeterReadings."""
        if not is_supervisor_or_admin(user):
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
            reading.full_clean()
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


class MeterReadingService:
    """Service layer for supervisor disposition (approval, holding, rejection) and audit trail."""

    @staticmethod
    @transaction.atomic
    def approve_reading(
        reading: MeterReading,
        supervisor,
        notes: str = "",
        allow_abnormal: bool = False,
    ) -> MeterReading:
        """Approve a normal Pending reading or a previously Held reading."""
        if not is_supervisor_or_admin(supervisor):
            raise PermissionDenied("Only supervisors or administrators can approve readings.")

        if reading.status == MeterReading.Status.APPROVED:
            raise ValidationError("Reading is already approved.")

        if reading.status == MeterReading.Status.REJECTED:
            raise ValidationError("Rejected readings cannot transition to another status.")

        if (
            reading.status == MeterReading.Status.PENDING
            and reading.is_abnormal
            and not allow_abnormal
            and not notes
        ):
            raise ValidationError(
                "Abnormal readings cannot be approved directly without review. "
                "Hold the reading for verification or provide an explicit review note."
            )

        old_status = reading.status
        reading.status = MeterReading.Status.APPROVED
        reading.reviewed_by = supervisor
        reading.reviewed_at = timezone.now()
        if notes:
            reading.rejection_reason = notes
        reading.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "rejection_reason",
                "updated_at",
            ]
        )

        AuditLog.objects.create(
            actor=supervisor,
            action="approve_reading",
            target_type="billing.MeterReading",
            target_id=reading.pk,
            reason=notes or "Approved meter reading.",
            old_snapshot={"status": old_status},
            new_snapshot={
                "status": reading.status,
                "reviewed_by": supervisor.username,
                "reviewed_at": reading.reviewed_at.isoformat(),
            },
        )
        return reading

    @staticmethod
    @transaction.atomic
    def hold_reading(
        reading: MeterReading,
        supervisor,
        reason: str = "",
    ) -> MeterReading:
        """Hold a reading for verification."""
        if not is_supervisor_or_admin(supervisor):
            raise PermissionDenied("Only supervisors or administrators can hold readings.")

        if reading.status == MeterReading.Status.HELD:
            raise ValidationError("Reading is already held.")

        if reading.status == MeterReading.Status.REJECTED:
            raise ValidationError("Rejected readings cannot transition to another status.")

        if reading.status == MeterReading.Status.APPROVED:
            raise ValidationError("Approved readings cannot transition to another status.")

        old_status = reading.status
        reading.status = MeterReading.Status.HELD
        reading.reviewed_by = supervisor
        reading.reviewed_at = timezone.now()
        reading.rejection_reason = reason
        reading.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "rejection_reason",
                "updated_at",
            ]
        )

        AuditLog.objects.create(
            actor=supervisor,
            action="hold_reading",
            target_type="billing.MeterReading",
            target_id=reading.pk,
            reason=reason or "Held reading for verification.",
            old_snapshot={"status": old_status},
            new_snapshot={
                "status": reading.status,
                "reviewed_by": supervisor.username,
                "reviewed_at": reading.reviewed_at.isoformat(),
            },
        )
        return reading

    @staticmethod
    @transaction.atomic
    def reject_reading(
        reading: MeterReading,
        supervisor,
        reason: str,
    ) -> MeterReading:
        """Reject an unusable reading with an explicit reason."""
        if not is_supervisor_or_admin(supervisor):
            raise PermissionDenied("Only supervisors or administrators can reject readings.")

        if not reason or not reason.strip():
            raise ValidationError("A reason is required when rejecting a meter reading.")

        if reading.status == MeterReading.Status.REJECTED:
            raise ValidationError("Reading is already rejected.")

        if reading.status == MeterReading.Status.APPROVED:
            raise ValidationError("Approved readings cannot transition to another status.")

        old_status = reading.status
        reading.status = MeterReading.Status.REJECTED
        reading.reviewed_by = supervisor
        reading.reviewed_at = timezone.now()
        reading.rejection_reason = reason.strip()
        reading.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "rejection_reason",
                "updated_at",
            ]
        )

        AuditLog.objects.create(
            actor=supervisor,
            action="reject_reading",
            target_type="billing.MeterReading",
            target_id=reading.pk,
            reason=reason.strip(),
            old_snapshot={"status": old_status},
            new_snapshot={
                "status": reading.status,
                "reviewed_by": supervisor.username,
                "reviewed_at": reading.reviewed_at.isoformat(),
                "rejection_reason": reading.rejection_reason,
            },
        )
        return reading
