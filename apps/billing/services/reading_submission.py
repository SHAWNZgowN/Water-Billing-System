"""Plumber meter-reading submission workflow.

Single owner of submission-time concerns: account/meter resolution and
eligibility, canonical payload and image hashing, idempotency
lookup/equivalence, reading persistence, and the tariff preview.

Supervisor disposition (approve/hold/reject) lives in
:mod:`apps.billing.services.reading_review`.
"""

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models.fields.files import FieldFile

from ..models import AuditLog, Meter, MeterReading, Tariff, WaterAccount
from ..permissions import is_admin, is_plumber_or_admin
from .reading_evaluation import (
    evaluate_account_meter_eligibility,
    evaluate_consumption,
    has_active_reading_for_period,
    previous_approved_reading_for,
)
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
    """Reading created (or replayed) by a submission, with its tariff preview."""

    reading: MeterReading
    tariff: Tariff
    calc_result: dict
    is_replay: bool = False


class ReadingSubmissionService:
    """Service layer for plumber meter-reading submission and idempotent replay."""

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
        meter_condition: str = "normal",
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

        normalized_condition = (meter_condition or "normal").strip().lower()
        valid_conditions = {choice for choice, _label in MeterReading.MeterCondition.choices}
        if normalized_condition not in valid_conditions:
            raise ValidationError(
                {"meter_condition": f"Invalid meter condition '{meter_condition}'."}
            )

        # Normalize raw identifiers first so idempotency replay and non-admin
        # route-assignment checks run before revealing whether an arbitrary
        # account or meter exists or is active.
        resolved_account_number = (
            account.account_number
            if account is not None
            else (str(account_number).strip() if account_number else "")
        )
        resolved_meter_serial = (
            meter.serial_number
            if meter is not None
            else (str(meter_serial_number).strip() if meter_serial_number else "")
        )
        if not resolved_account_number:
            raise ValidationError({"account_number": "Account number is required."})
        if not resolved_meter_serial:
            raise ValidationError({"meter_serial_number": "Meter serial number is required."})

        image_hash = cls.compute_image_hash(meter_image)
        canonical_payload = cls.canonicalize_payload(
            account_number=resolved_account_number,
            meter_serial_number=resolved_meter_serial,
            billing_period=billing_period,
            reading_date=reading_date,
            current_reading=current_reading,
            remarks=remarks,
            image_hash=image_hash,
            meter_condition=normalized_condition,
        )
        payload_hash = cls.compute_canonical_payload_hash(canonical_payload)

        # Pre-check for existing submission by this user (retry-safe replay
        # without re-enforcing assignment so timeout retries stay safe).
        replay = cls.replay_existing_submission(
            submitting_user, client_submission_id, canonical_payload
        )
        if replay is not None:
            return replay

        # For non-admin Meter Readers, enforce Route Assignment / Route Stop
        # authorization before revealing account/meter existence or status.
        if not is_admin(submitting_user):
            route_stop = cls.resolve_assigned_route_stop_by_identifiers(
                submitting_user,
                resolved_account_number,
                resolved_meter_serial,
                billing_period,
            )
            account = account or route_stop.account
            meter = meter or route_stop.meter
        else:
            account = account or cls.resolve_account(resolved_account_number)
            meter = meter or cls.resolve_meter(resolved_meter_serial)
            route_stop = cls.resolve_assigned_route_stop(
                submitting_user, account, meter, billing_period
            )

        eligibility_errors = evaluate_account_meter_eligibility(account, meter)
        if eligibility_errors:
            raise ValidationError(eligibility_errors)

        # Ensure duplicate active (non-rejected) account and billing period does not exist
        if has_active_reading_for_period(account, billing_period):
            # Check if this existing reading matches our submission in a concurrent race
            replay = cls.replay_existing_submission(
                submitting_user, client_submission_id, canonical_payload
            )
            if replay is not None:
                return replay

            raise ValidationError(
                {
                    "billing_period": (
                        f"Reading for account '{account.account_number}' "
                        f"and period '{billing_period}' already exists."
                    )
                }
            )

        previous_reading = previous_approved_reading_for(
            account.id, meter.id, billing_period, meter.initial_reading
        )
        consumption, is_abnormal = evaluate_consumption(current_reading, previous_reading)

        # Tariff resolution and charge calculation preview (no Bill created!)
        try:
            tariff = TariffService.get_tariff_for_period(account.classification, billing_period)
        except ValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise
            msg = exc.messages[0] if hasattr(exc, "messages") and exc.messages else str(exc)
            raise ValidationError({"billing_period": msg})
        calc_result = tariff.calculate_charges(consumption)

        # Create Pending MeterReading with client_submission_id and payload hash
        # meter_condition is observational only: never alters abnormal/review/billability.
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
            meter_condition=normalized_condition,
            route_stop=route_stop,
            submitting_user=submitting_user,
            batch=None,
            client_submission_id=client_submission_id,
            canonical_payload_hash=payload_hash,
            is_abnormal=is_abnormal,
            status=MeterReading.Status.PENDING,
        )
        try:
            cls.persist_pending_reading(reading, submitting_user, client_submission_id)
        except IntegrityError:
            # Race condition under concurrent requests: either the winning
            # transaction committed this same client_submission_id (replay) or
            # another submission won the active account-period uniqueness slot.
            replay = cls.replay_existing_submission(
                submitting_user, client_submission_id, canonical_payload
            )
            if replay is not None:
                return replay
            if has_active_reading_for_period(account, billing_period):
                raise ValidationError(
                    {
                        "billing_period": (
                            f"Reading for account '{account.account_number}' "
                            f"and period '{billing_period}' already exists."
                        )
                    }
                )
            raise

        return ReadingSubmissionResult(
            reading=reading,
            tariff=tariff,
            calc_result=calc_result,
            is_replay=False,
        )

    @staticmethod
    def resolve_account(account_number: Optional[str]) -> WaterAccount:
        """Resolve an account by account number, reporting errors against the request field."""
        resolved_number = str(account_number).strip() if account_number else ""
        if not resolved_number:
            raise ValidationError({"account_number": "Account number is required."})
        try:
            return WaterAccount.objects.select_related("classification", "customer").get(
                account_number=resolved_number
            )
        except WaterAccount.DoesNotExist:
            raise ValidationError({"account_number": f"Account '{resolved_number}' not found."})

    @staticmethod
    def resolve_meter(meter_serial_number: Optional[str]) -> Meter:
        """Resolve a meter by serial number, reporting errors against the request field."""
        resolved_serial = str(meter_serial_number).strip() if meter_serial_number else ""
        if not resolved_serial:
            raise ValidationError({"meter_serial_number": "Meter serial number is required."})
        try:
            return Meter.objects.select_related("account").get(serial_number=resolved_serial)
        except Meter.DoesNotExist:
            raise ValidationError({"meter_serial_number": f"Meter '{resolved_serial}' not found."})

    @staticmethod
    def resolve_assigned_route_stop_by_identifiers(
        submitting_user,
        account_number: str,
        meter_serial_number: str,
        billing_period: str,
    ):
        """Enforce active route-stop assignment by raw identifiers before existence lookups."""
        from ..models import RouteAssignment, RouteStop

        assigned_route_ids = RouteAssignment.objects.filter(
            reader=submitting_user,
            billing_period=billing_period,
            status=RouteAssignment.Status.ACTIVE,
        ).values_list("route_id", flat=True)
        stop = (
            RouteStop.objects.filter(
                route_id__in=assigned_route_ids,
                account__account_number=account_number,
                meter__serial_number=meter_serial_number,
                is_active=True,
            )
            .select_related("route", "account__classification", "account__customer", "meter")
            .order_by("route_id", "sequence")
            .first()
        )
        if stop is None:
            raise PermissionDenied(
                "Account/meter is not part of your active assigned route stops "
                f"for billing period '{billing_period}'."
            )
        return stop

    @staticmethod
    def resolve_assigned_route_stop(submitting_user, account, meter, billing_period):
        """Resolve the active assigned route stop or enforce the 403 boundary.

        Plumbers must have an active Route Assignment for the billing period
        whose route contains an active Route Stop matching account/meter.
        Administrators keep operational support access: link the stop when one
        matches, otherwise proceed without a link (imports/history stay valid).
        """
        # Deferred imports avoid a service/model cycle at module load.
        from ..models import RouteAssignment, RouteStop

        assigned_route_ids = RouteAssignment.objects.filter(
            reader=submitting_user,
            billing_period=billing_period,
            status=RouteAssignment.Status.ACTIVE,
        ).values_list("route_id", flat=True)
        stop = (
            RouteStop.objects.filter(
                route_id__in=assigned_route_ids,
                account=account,
                meter=meter,
                is_active=True,
            )
            .select_related("route")
            .order_by("route_id", "sequence")
            .first()
        )
        if is_admin(submitting_user):
            return stop
        if stop is None:
            raise PermissionDenied(
                "Account/meter is not part of your active assigned route stops "
                f"for billing period '{billing_period}'."
            )
        return stop

    @classmethod
    def replay_existing_submission(
        cls,
        submitting_user,
        client_submission_id: Optional[uuid.UUID],
        canonical_payload: dict,
    ) -> Optional[ReadingSubmissionResult]:
        """Resolve an idempotent retry of this user's submission.

        Returns ``None`` when no prior submission exists for this user and
        ``client_submission_id``, a replay result when an equivalent submission is
        already committed, and raises :class:`ReadingSubmissionConflictError` when the
        same id was reused with a different payload. Lookups are always scoped to
        ``submitting_user`` so one plumber can never replay or discover another's
        submission.
        """
        if not client_submission_id:
            return None
        committed = cls.lookup_submission(submitting_user, client_submission_id)
        if committed is None:
            return None
        if not cls.is_payload_equivalent(committed, canonical_payload):
            raise ReadingSubmissionConflictError()

        tariff = TariffService.get_tariff_for_period(
            committed.account.classification, committed.billing_period
        )
        calc_result = tariff.calculate_charges(committed.consumption)
        return ReadingSubmissionResult(
            reading=committed,
            tariff=tariff,
            calc_result=calc_result,
            is_replay=True,
        )

    @staticmethod
    def persist_pending_reading(
        reading: MeterReading,
        submitting_user,
        client_submission_id: Optional[uuid.UUID] = None,
    ) -> MeterReading:
        """Save a validated Pending reading together with its submission audit event.

        The nested ``atomic`` block is a savepoint: the reading row and its audit
        event commit or roll back together, so a later failure cannot leave a
        reading without its audit trail. Any failure also removes the uploaded
        image, because file storage is not transactional. Errors still propagate
        so the caller can attempt replay resolution on an integrity race.
        """
        committed_name = None
        try:
            with transaction.atomic():
                reading.save()
                # Record the committed storage path: only a name produced by
                # save() is safe to delete during cleanup.
                committed_name = reading.meter_image.name if reading.meter_image else None
                AuditLog.objects.create(
                    actor=submitting_user,
                    action="submit_reading",
                    target_type="billing.MeterReading",
                    target_id=reading.pk,
                    reason=(
                        f"Plumber API submitted reading for account "
                        f"{reading.account.account_number} ({reading.billing_period})."
                    ),
                    new_snapshot={
                        "account_number": reading.account.account_number,
                        "meter_serial_number": reading.meter.serial_number,
                        "billing_period": reading.billing_period,
                        "reading_date": str(reading.reading_date),
                        "current_reading": str(reading.current_reading),
                        "previous_reading": str(reading.previous_reading),
                        "consumption": str(reading.consumption),
                        "is_abnormal": reading.is_abnormal,
                        "meter_condition": reading.meter_condition,
                        "route_stop_id": reading.route_stop_id,
                        "status": reading.status,
                        "client_submission_id": (
                            str(client_submission_id) if client_submission_id else None
                        ),
                        "has_meter_image": bool(reading.meter_image),
                    },
                )
        except Exception:
            ReadingSubmissionService.discard_orphaned_image(reading, committed_name)
            raise
        return reading

    @staticmethod
    def discard_orphaned_image(reading: MeterReading, committed_name: Optional[str]) -> None:
        """Delete the uploaded image left behind by a failed submission.

        File storage is not transactional, so a rolled-back reading can leave the
        uploaded image behind. Only ``committed_name`` is eligible: it is the path
        assigned by ``save()``, never the client-supplied filename. Best effort, so
        a cleanup failure never masks the original submission error.
        """
        image = reading.meter_image
        if not committed_name or not image or not hasattr(image, "storage"):
            return
        try:
            image.storage.delete(committed_name)
        except (OSError, IOError) as exc:
            logger.warning("Failed to delete orphaned meter image %s: %s", committed_name, exc)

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
        meter_condition: str = "normal",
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
            "meter_condition": (str(meter_condition or "normal").strip().lower() or "normal"),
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
        # Meter condition participates in idempotency: changed condition conflicts.
        expected_condition = (canonical_payload.get("meter_condition") or "normal").strip().lower()
        if (reading.meter_condition or "normal") != expected_condition:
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
