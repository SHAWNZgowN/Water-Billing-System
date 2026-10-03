import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import AuditLog, Meter, MeterReading, Tariff, WaterAccount
from ..permissions import is_plumber_or_admin, is_supervisor_or_admin
from .tariff import TariffService

logger = logging.getLogger(__name__)


class ReadingSubmissionConflictError(ValidationError):
    """Raised when a client_submission_id is reused with conflicting payload data."""

    def __init__(
        self,
        message: str = (
            "A submission with this client_submission_id already exists "
            "with different payload data."
        ),
        code: str = "idempotency_conflict",
    ):
        super().__init__(message, code=code)
        self.detail = {
            "detail": message,
            "code": code,
            "client_submission_id": [message],
        }


@dataclass
class ReadingSubmissionResult:
    """Result of a meter reading submission, supporting tuple unpacking and idempotency flag."""

    reading: MeterReading
    tariff: Tariff
    calc_result: dict
    is_replay: bool = False

    def __iter__(self):
        return iter((self.reading, self.tariff, self.calc_result))

    def __getitem__(self, index):
        return (self.reading, self.tariff, self.calc_result)[index]


class MeterReadingService:
    """Service layer for supervisor disposition (approval, holding, rejection) and audit trail."""

    @staticmethod
    def compute_image_hash(image_file) -> str:
        """Compute SHA-256 hash of an uploaded image or stored file, preserving file pointer."""
        if not image_file:
            return ""
        pos = 0
        if hasattr(image_file, "tell"):
            try:
                pos = image_file.tell()
            except (OSError, ValueError):
                pos = 0
        if hasattr(image_file, "seek"):
            try:
                image_file.seek(0)
            except (OSError, ValueError):
                pass

        hasher = hashlib.sha256()
        try:
            if hasattr(image_file, "chunks"):
                for chunk in image_file.chunks():
                    hasher.update(chunk)
            elif hasattr(image_file, "read"):
                while True:
                    chunk = image_file.read(65536)
                    if not chunk:
                        break
                    if isinstance(chunk, str):
                        chunk = chunk.encode("utf-8")
                    hasher.update(chunk)
            elif hasattr(image_file, "open"):
                with image_file.open("rb") as f:
                    while True:
                        chunk = f.read(65536)
                        if not chunk:
                            break
                        hasher.update(chunk)
        finally:
            if hasattr(image_file, "seek"):
                try:
                    image_file.seek(pos)
                except (OSError, ValueError):
                    pass
            from django.db.models.fields.files import FieldFile

            if isinstance(image_file, FieldFile):
                try:
                    image_file.close()
                except (OSError, IOError) as exc:
                    logger.debug("Failed to close FieldFile during hash calculation: %s", exc)
        return hasher.hexdigest()

    @staticmethod
    def canonicalize_payload(
        *,
        account_number: str,
        meter_serial_number: str,
        billing_period: str,
        reading_date: date | str,
        current_reading: Decimal | str | float,
        remarks: str = "",
        image_hash: Optional[str] = None,
    ) -> dict:
        """Create a normalized canonical representation of a meter reading submission payload."""
        date_str = str(reading_date)
        if isinstance(reading_date, date):
            date_str = reading_date.isoformat()
        quantized_reading = Decimal(str(current_reading)).quantize(Decimal("0.001"))
        return {
            "account_number": str(account_number).strip(),
            "meter_serial_number": str(meter_serial_number).strip(),
            "billing_period": str(billing_period).strip(),
            "reading_date": date_str,
            "current_reading": str(quantized_reading),
            "remarks": (str(remarks) if remarks else "").strip(),
            "image_hash": str(image_hash).strip() if image_hash else "",
        }

    @staticmethod
    def compute_canonical_payload_hash(canonical_payload: dict) -> str:
        """Compute SHA-256 hash for a canonical payload dictionary."""
        serialized = json.dumps(canonical_payload, sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    @staticmethod
    def lookup_submission(
        submitting_user,
        client_submission_id: Optional[uuid.UUID],
    ) -> Optional[MeterReading]:
        """Look up an existing submission by submitting user and client_submission_id."""
        if not submitting_user or not client_submission_id:
            return None
        return (
            MeterReading.objects.filter(
                submitting_user=submitting_user,
                client_submission_id=client_submission_id,
            )
            .select_related("account", "meter", "account__classification")
            .first()
        )

    @classmethod
    def is_payload_equivalent(
        cls,
        reading: MeterReading,
        canonical_payload: dict,
    ) -> bool:
        """Verify whether an existing MeterReading matches a canonical submission payload."""
        payload_hash = cls.compute_canonical_payload_hash(canonical_payload)
        if reading.canonical_payload_hash and reading.canonical_payload_hash == payload_hash:
            return True

        if reading.account.account_number != canonical_payload["account_number"]:
            return False
        if reading.meter.serial_number != canonical_payload["meter_serial_number"]:
            return False
        if reading.billing_period != canonical_payload["billing_period"]:
            return False
        if reading.reading_date.isoformat() != canonical_payload["reading_date"]:
            return False
        reading_quantized = Decimal(str(reading.current_reading)).quantize(Decimal("0.001"))
        payload_quantized = Decimal(canonical_payload["current_reading"]).quantize(
            Decimal("0.001")
        )
        if reading_quantized != payload_quantized:
            return False
        if (reading.remarks or "").strip() != canonical_payload["remarks"]:
            return False

        has_reading_image = bool(reading.meter_image and reading.meter_image.name)
        payload_img_hash = canonical_payload.get("image_hash") or ""
        has_payload_image = bool(payload_img_hash)
        if has_reading_image != has_payload_image:
            return False
        if has_reading_image:
            try:
                reading_img_hash = cls.compute_image_hash(reading.meter_image)
                if reading_img_hash != payload_img_hash:
                    return False
            except Exception:
                return False

        return True

    @staticmethod
    @transaction.atomic
    def approve_reading(
        reading: MeterReading,
        supervisor,
        notes: str = "",
        allow_abnormal: bool = False,
        check_permission: bool = True,
    ) -> MeterReading:
        """Approve a normal Pending reading or a previously Held reading."""
        if check_permission and not is_supervisor_or_admin(supervisor):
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
        check_permission: bool = True,
    ) -> MeterReading:
        """Hold a reading for verification."""
        if check_permission and not is_supervisor_or_admin(supervisor):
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
        check_permission: bool = True,
    ) -> MeterReading:
        """Reject an unusable reading with an explicit reason."""
        if check_permission and not is_supervisor_or_admin(supervisor):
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

    @classmethod
    @transaction.atomic
    def submit_reading(
        cls,
        *,
        submitting_user,
        account: Optional[WaterAccount] = None,
        meter: Optional[Meter] = None,
        account_number: Optional[str] = None,
        meter_serial_number: Optional[str] = None,
        billing_period: str,
        reading_date: date,
        current_reading: Decimal,
        remarks: str = "",
        meter_image=None,
        client_submission_id: Optional[uuid.UUID] = None,
        check_permission: bool = True,
    ) -> ReadingSubmissionResult:
        """Submit a plumber meter reading with server-calculated consumption and charges preview.

        Sole owner of stateful submission policy (service-layer pattern):
        account/meter resolution and eligibility, account-period uniqueness,
        idempotency comparison, previous Approved selection, consumption,
        tariff coverage, and preview calculation.

        Accepts either model instances (service seam) or request-field
        identifiers (HTTP seam). Resolution errors remain attributable to
        ``account_number`` / ``meter_serial_number`` request fields.

        Idempotent and retry-safe:
        - If client_submission_id was already processed for this user with equivalent payload,
          returns original reading preview without creating duplicate MeterReading.
        - If client_submission_id was reused with conflicting payload data,
          raises ReadingSubmissionConflictError.
        - Scoped strictly to submitting_user.
        """
        if check_permission and not is_plumber_or_admin(submitting_user):
            raise PermissionDenied("Only plumbers or administrators can submit meter readings.")

        # Stateful resolution owned here so the DRF serializer stays
        # transport-only (parsing + primitive validation + image checks).
        if account is None:
            resolved_number = str(account_number).strip() if account_number else ""
            if not resolved_number:
                raise ValidationError({"account_number": "Account number is required."})
            try:
                account = WaterAccount.objects.select_related(
                    "classification", "customer"
                ).get(account_number=resolved_number)
            except WaterAccount.DoesNotExist:
                raise ValidationError(
                    {"account_number": f"Account '{resolved_number}' not found."}
                )
        if meter is None:
            resolved_serial = str(meter_serial_number).strip() if meter_serial_number else ""
            if not resolved_serial:
                raise ValidationError({"meter_serial_number": "Meter serial number is required."})
            try:
                meter = Meter.objects.select_related("account").get(
                    serial_number=resolved_serial
                )
            except Meter.DoesNotExist:
                raise ValidationError(
                    {"meter_serial_number": f"Meter '{resolved_serial}' not found."}
                )

        image_hash = cls.compute_image_hash(meter_image)
        canonical_payload = cls.canonicalize_payload(
            account_number=account.account_number,
            meter_serial_number=meter.serial_number,
            billing_period=billing_period,
            reading_date=reading_date,
            current_reading=current_reading,
            remarks=remarks,
            image_hash=image_hash,
        )
        payload_hash = cls.compute_canonical_payload_hash(canonical_payload)

        # Pre-check for existing submission by this user
        if client_submission_id:
            existing = cls.lookup_submission(submitting_user, client_submission_id)
            if existing:
                if cls.is_payload_equivalent(existing, canonical_payload):
                    tariff = TariffService.get_tariff_for_period(
                        existing.account.classification, existing.billing_period
                    )
                    calc_result = TariffService.calculate_bill_amount(tariff, existing.consumption)
                    return ReadingSubmissionResult(
                        reading=existing,
                        tariff=tariff,
                        calc_result=calc_result,
                        is_replay=True,
                    )
                raise ReadingSubmissionConflictError()

        # Ensure meter belongs to account
        if meter.account_id != account.id:
            raise ValidationError(
                {
                    "meter_serial_number": (
                        f"Meter '{meter.serial_number}' does not belong "
                        f"to account '{account.account_number}'."
                    )
                }
            )

        # Ensure meter is active
        if not meter.is_active:
            raise ValidationError(
                {"meter_serial_number": f"Meter '{meter.serial_number}' is inactive."}
            )

        # Ensure duplicate account and billing period does not exist
        if MeterReading.objects.filter(account=account, billing_period=billing_period).exists():
            # Check if this existing reading matches our submission in a concurrent race
            if client_submission_id:
                committed = cls.lookup_submission(submitting_user, client_submission_id)
                if committed:
                    if cls.is_payload_equivalent(committed, canonical_payload):
                        tariff = TariffService.get_tariff_for_period(
                            committed.account.classification, committed.billing_period
                        )
                        calc_result = TariffService.calculate_bill_amount(
                            tariff, committed.consumption
                        )
                        return ReadingSubmissionResult(
                            reading=committed,
                            tariff=tariff,
                            calc_result=calc_result,
                            is_replay=True,
                        )
                    raise ReadingSubmissionConflictError()

            raise ValidationError(
                {
                    "billing_period": (
                        f"Reading for account '{account.account_number}' "
                        f"and period '{billing_period}' already exists."
                    )
                }
            )

        # Previous Approved reading or meter initial reading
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
            previous_reading = prev_approved.current_reading
        else:
            previous_reading = meter.initial_reading

        # Current reading cannot be less than previous reading
        consumption = current_reading - previous_reading
        if consumption < Decimal("0.000"):
            raise ValidationError(
                {
                    "current_reading": (
                        f"Current reading ({current_reading}) cannot be less than "
                        f"previous reading ({previous_reading})."
                    )
                }
            )

        # Configurable abnormal consumption threshold
        abnormal_threshold = Decimal(
            str(getattr(settings, "ABNORMAL_CONSUMPTION_THRESHOLD", 50.0))
        )
        is_abnormal = consumption > abnormal_threshold

        # Tariff resolution and charge calculation preview (no Bill created!)
        try:
            tariff = TariffService.get_tariff_for_period(account.classification, billing_period)
        except ValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise
            msg = exc.messages[0] if hasattr(exc, "messages") and exc.messages else str(exc)
            raise ValidationError({"billing_period": msg})
        calc_result = TariffService.calculate_bill_amount(tariff, consumption)

        # Create Pending MeterReading with client_submission_id and payload hash
        reading = MeterReading(
            account=account,
            meter=meter,
            billing_period=billing_period,
            reading_date=reading_date,
            current_reading=current_reading,
            previous_reading=previous_reading,
            consumption=consumption,
            remarks=remarks or "",
            meter_image=meter_image,
            submitting_user=submitting_user,
            batch=None,
            client_submission_id=client_submission_id,
            canonical_payload_hash=payload_hash,
            is_abnormal=is_abnormal,
            status=MeterReading.Status.PENDING,
        )
        reading.full_clean()

        saved_file_name = None
        try:
            with transaction.atomic():
                reading.save()
                if reading.meter_image and reading.meter_image.name:
                    saved_file_name = reading.meter_image.name

                # Audit trail
                sub_id_str = str(client_submission_id) if client_submission_id else None
                AuditLog.objects.create(
                    actor=submitting_user,
                    action="submit_reading",
                    target_type="billing.MeterReading",
                    target_id=reading.pk,
                    reason=(
                        f"Plumber API submitted reading for account "
                        f"{account.account_number} ({billing_period})."
                    ),
                    new_snapshot={
                        "account_number": account.account_number,
                        "meter_serial_number": meter.serial_number,
                        "billing_period": reading.billing_period,
                        "reading_date": str(reading.reading_date),
                        "current_reading": str(reading.current_reading),
                        "previous_reading": str(reading.previous_reading),
                        "consumption": str(reading.consumption),
                        "is_abnormal": reading.is_abnormal,
                        "status": reading.status,
                        "client_submission_id": sub_id_str,
                        "has_meter_image": bool(reading.meter_image),
                    },
                )
        except IntegrityError:
            if saved_file_name and reading.meter_image and hasattr(reading.meter_image, "storage"):
                try:
                    reading.meter_image.storage.delete(saved_file_name)
                except (OSError, IOError) as exc:
                    logger.warning(
                        "Failed to delete orphaned meter image %s: %s", saved_file_name, exc
                    )
            # Race condition under concurrent requests with the same user and UUID
            if client_submission_id:
                committed = cls.lookup_submission(submitting_user, client_submission_id)
                if committed:
                    if cls.is_payload_equivalent(committed, canonical_payload):
                        tariff = TariffService.get_tariff_for_period(
                            committed.account.classification, committed.billing_period
                        )
                        calc_result = TariffService.calculate_bill_amount(
                            tariff, committed.consumption
                        )
                        return ReadingSubmissionResult(
                            reading=committed,
                            tariff=tariff,
                            calc_result=calc_result,
                            is_replay=True,
                        )
                    raise ReadingSubmissionConflictError()
            raise
        except Exception:
            if saved_file_name and reading.meter_image and hasattr(reading.meter_image, "storage"):
                try:
                    reading.meter_image.storage.delete(saved_file_name)
                except (OSError, IOError) as exc:
                    logger.warning(
                        "Failed to delete orphaned meter image %s: %s", saved_file_name, exc
                    )
            raise

        return ReadingSubmissionResult(
            reading=reading,
            tariff=tariff,
            calc_result=calc_result,
            is_replay=False,
        )
