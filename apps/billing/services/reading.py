import uuid
from datetime import date
from decimal import Decimal
from typing import Optional

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from ..models import AuditLog, Meter, MeterReading, Tariff, WaterAccount
from ..permissions import is_plumber_or_admin, is_supervisor_or_admin
from .tariff import TariffService


class MeterReadingService:
    """Service layer for supervisor disposition (approval, holding, rejection) and audit trail."""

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

    @staticmethod
    @transaction.atomic
    def submit_reading(
        *,
        submitting_user,
        account: WaterAccount,
        meter: Meter,
        billing_period: str,
        reading_date: date,
        current_reading: Decimal,
        remarks: str = "",
        client_submission_id: Optional[uuid.UUID] = None,
        check_permission: bool = True,
    ) -> tuple[MeterReading, Tariff, dict]:
        """Submit a plumber meter reading with server-calculated consumption and charges preview.

        Creates exactly one Pending MeterReading and does NOT generate an official Bill.
        """
        if check_permission and not is_plumber_or_admin(submitting_user):
            raise PermissionDenied("Only plumbers or administrators can submit meter readings.")

        # Ensure meter belongs to account
        if meter.account_id != account.id:
            raise ValidationError(
                {
                    "meter": (
                        f"Meter '{meter.serial_number}' does not belong "
                        f"to account '{account.account_number}'."
                    )
                }
            )

        # Ensure meter is active
        if not meter.is_active:
            raise ValidationError({"meter": f"Meter '{meter.serial_number}' is inactive."})

        # Ensure duplicate account and billing period does not exist
        if MeterReading.objects.filter(account=account, billing_period=billing_period).exists():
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
        tariff = TariffService.get_tariff_for_period(account.classification, billing_period)
        calc_result = TariffService.calculate_bill_amount(tariff, consumption)

        # Create Pending MeterReading
        reading = MeterReading(
            account=account,
            meter=meter,
            billing_period=billing_period,
            reading_date=reading_date,
            current_reading=current_reading,
            previous_reading=previous_reading,
            consumption=consumption,
            remarks=remarks or "",
            submitting_user=submitting_user,
            batch=None,
            is_abnormal=is_abnormal,
            status=MeterReading.Status.PENDING,
        )
        reading.full_clean()
        reading.save()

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
            },
        )

        return reading, tariff, calc_result
