"""Plumber meter-reading submission workflow.

Single owner of submission-time concerns: account/meter resolution and
eligibility, idempotency lookup/equivalence, reading persistence, and the
tariff preview. Canonical payload and streaming image hashing live in the
private :mod:`apps.billing.services._submission_hash` module.

Supervisor disposition (approve/hold/reject) lives in
:mod:`apps.billing.services.reading_review`.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Optional

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction

from ..models import AuditLog, Meter, MeterReading, Tariff, WaterAccount
from ..permissions import is_admin, is_plumber_or_admin
from ._submission_hash import (
    canonicalize_payload,
    compute_canonical_payload_hash,
    compute_image_hash,
    is_payload_equivalent,
)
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


@dataclass(frozen=True)
class ReadingSubmissionInput:
    """Typed input structure for submitting one field meter reading."""

    submitting_user: Any
    billing_period: str
    reading_date: date
    current_reading: Decimal
    account: Optional[WaterAccount] = None
    meter: Optional[Meter] = None
    account_number: Optional[str] = None
    meter_serial_number: Optional[str] = None
    remarks: str = ""
    meter_image: Any = None
    meter_condition: str = "normal"
    client_submission_id: Optional[uuid.UUID] = None
    check_permission: bool = True


@dataclass
class ReadingSubmissionResult:
    """Reading created (or replayed) by a submission, with its tariff preview."""

    reading: MeterReading
    tariff: Tariff
    calc_result: dict
    is_replay: bool = False


class ReadingSubmissionService:
    """Deep service seam for plumber meter-reading submission and idempotent replay."""

    @classmethod
    @transaction.atomic
    def submit_reading(cls, submission: ReadingSubmissionInput) -> ReadingSubmissionResult:
        """Submit a plumber meter reading with server-calculated consumption and charges preview.

        Sole public entry point for stateful submission policy:
        account/meter resolution and eligibility, account-period uniqueness,
        idempotency comparison, previous Approved selection, consumption,
        tariff coverage, and preview calculation.
        """
        submitting_user = submission.submitting_user
        billing_period = submission.billing_period
        reading_date = submission.reading_date
        current_reading = submission.current_reading
        account = submission.account
        meter = submission.meter
        remarks = submission.remarks
        meter_image = submission.meter_image
        client_submission_id = submission.client_submission_id

        if submission.check_permission and not is_plumber_or_admin(submitting_user):
            raise PermissionDenied("Only plumbers or administrators can submit meter readings.")

        normalized_condition = (submission.meter_condition or "normal").strip().lower()
        valid_conditions = {choice for choice, _label in MeterReading.MeterCondition.choices}
        if normalized_condition not in valid_conditions:
            raise ValidationError(
                {"meter_condition": f"Invalid meter condition '{submission.meter_condition}'."}
            )

        # Normalize raw identifiers first so idempotency replay and non-admin
        # route-assignment checks run before revealing whether an arbitrary
        # account or meter exists or is active.
        resolved_account_number = (
            account.account_number
            if account is not None
            else (str(submission.account_number).strip() if submission.account_number else "")
        )
        resolved_meter_serial = (
            meter.serial_number
            if meter is not None
            else (
                str(submission.meter_serial_number).strip()
                if submission.meter_serial_number
                else ""
            )
        )
        if not resolved_account_number:
            raise ValidationError({"account_number": "Account number is required."})
        if not resolved_meter_serial:
            raise ValidationError({"meter_serial_number": "Meter serial number is required."})

        image_hash = compute_image_hash(meter_image)
        canonical_payload = canonicalize_payload(
            account_number=resolved_account_number,
            meter_serial_number=resolved_meter_serial,
            billing_period=billing_period,
            reading_date=reading_date,
            current_reading=current_reading,
            remarks=remarks,
            image_hash=image_hash,
            meter_condition=normalized_condition,
        )
        payload_hash = compute_canonical_payload_hash(canonical_payload)

        # Pre-check for existing submission by this user (retry-safe replay
        # without re-enforcing assignment so timeout retries stay safe).
        replay = cls._replay_existing_submission(
            submitting_user, client_submission_id, canonical_payload
        )
        if replay is not None:
            return replay

        # For non-admin Meter Readers, enforce Route Assignment / Route Stop
        # authorization before revealing account/meter existence or status.
        if not is_admin(submitting_user):
            route_stop = cls._resolve_assigned_route_stop_by_identifiers(
                submitting_user,
                resolved_account_number,
                resolved_meter_serial,
                billing_period,
            )
            account = account or route_stop.account
            meter = meter or route_stop.meter
        else:
            account = account or cls._resolve_account(resolved_account_number)
            meter = meter or cls._resolve_meter(resolved_meter_serial)
            route_stop = cls._resolve_assigned_route_stop(
                submitting_user, account, meter, billing_period
            )

        eligibility_errors = evaluate_account_meter_eligibility(account, meter)
        if eligibility_errors:
            raise ValidationError(eligibility_errors)

        # Ensure duplicate active (non-rejected) account and billing period does not exist
        if has_active_reading_for_period(account, billing_period):
            replay = cls._replay_existing_submission(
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
            cls._persist_pending_reading(reading, submitting_user, client_submission_id)
        except IntegrityError:
            replay = cls._replay_existing_submission(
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
    def _resolve_account(account_number: str) -> WaterAccount:
        try:
            return WaterAccount.objects.select_related("classification", "customer").get(
                account_number=account_number
            )
        except WaterAccount.DoesNotExist:
            raise ValidationError({"account_number": f"Account '{account_number}' not found."})

    @staticmethod
    def _resolve_meter(meter_serial_number: str) -> Meter:
        try:
            return Meter.objects.select_related("account").get(serial_number=meter_serial_number)
        except Meter.DoesNotExist:
            raise ValidationError(
                {"meter_serial_number": f"Meter '{meter_serial_number}' not found."}
            )

    @staticmethod
    def _resolve_assigned_route_stop_by_identifiers(
        submitting_user,
        account_number: str,
        meter_serial_number: str,
        billing_period: str,
    ):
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
    def _resolve_assigned_route_stop(submitting_user, account, meter, billing_period):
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
    def _replay_existing_submission(
        cls,
        submitting_user,
        client_submission_id: Optional[uuid.UUID],
        canonical_payload: dict,
    ) -> Optional[ReadingSubmissionResult]:
        if not client_submission_id:
            return None
        committed = cls._lookup_submission(submitting_user, client_submission_id)
        if committed is None:
            return None
        if not is_payload_equivalent(committed, canonical_payload):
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
    def _lookup_submission(
        submitting_user,
        client_submission_id: Optional[uuid.UUID],
    ) -> Optional[MeterReading]:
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
    def _persist_pending_reading(
        cls,
        reading: MeterReading,
        submitting_user,
        client_submission_id: Optional[uuid.UUID] = None,
    ) -> MeterReading:
        committed_name = None
        try:
            with transaction.atomic():
                reading.save()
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
            cls._discard_orphaned_image(reading, committed_name)
            raise
        return reading

    @staticmethod
    def _discard_orphaned_image(reading: MeterReading, committed_name: Optional[str]) -> None:
        image = reading.meter_image
        if not committed_name or not image or not hasattr(image, "storage"):
            return
        try:
            image.storage.delete(committed_name)
        except (OSError, IOError) as exc:
            logger.warning("Failed to delete orphaned meter image %s: %s", committed_name, exc)
