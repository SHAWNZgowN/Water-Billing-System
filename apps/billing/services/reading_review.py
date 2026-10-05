"""Supervisor review and disposition of submitted meter readings.

Single owner of approve/hold/reject transitions and their audit events,
including the abnormal-reading approval safeguard.

Reading submission lives in
:mod:`apps.billing.services.reading_submission`.
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from ..models import AuditLog, MeterReading
from ..permissions import is_supervisor_or_admin


class ReadingReviewService:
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
