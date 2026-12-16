"""Supervisor review and disposition of submitted meter readings.

Single owner of approve/hold/reject transitions and their audit events,
including the abnormal-reading approval safeguard.

Reading submission lives in
:mod:`apps.billing.services.reading_submission`.
"""

from dataclasses import dataclass

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from ..models import AuditLog, MeterReading
from ..permissions import is_supervisor_or_admin


@dataclass
class BulkReviewResult:
    updated_count: int
    skipped_abnormal_count: int = 0
    skipped_count: int = 0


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

        locked = MeterReading.objects.select_for_update().get(pk=reading.pk)

        if locked.status == MeterReading.Status.APPROVED:
            raise ValidationError("Reading is already approved.")

        if locked.status == MeterReading.Status.REJECTED:
            raise ValidationError("Rejected readings cannot transition to another status.")

        if (
            locked.status == MeterReading.Status.PENDING
            and locked.is_abnormal
            and not allow_abnormal
            and not notes
        ):
            raise ValidationError(
                "Abnormal readings cannot be approved directly without review. "
                "Hold the reading for verification or provide an explicit review note."
            )

        old_status = locked.status
        locked.status = MeterReading.Status.APPROVED
        locked.reviewed_by = supervisor
        locked.reviewed_at = timezone.now()
        locked.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "updated_at",
            ]
        )
        reading.status = locked.status
        reading.reviewed_by = locked.reviewed_by
        reading.reviewed_at = locked.reviewed_at

        AuditLog.objects.create(
            actor=supervisor,
            action="approve_reading",
            target_type="billing.MeterReading",
            target_id=locked.pk,
            reason=notes or "Approved meter reading.",
            old_snapshot={"status": old_status},
            new_snapshot={
                "status": locked.status,
                "reviewed_by": supervisor.username,
                "reviewed_at": locked.reviewed_at.isoformat(),
            },
        )
        return locked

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

        locked = MeterReading.objects.select_for_update().get(pk=reading.pk)

        if locked.status == MeterReading.Status.HELD:
            raise ValidationError("Reading is already held.")

        if locked.status == MeterReading.Status.REJECTED:
            raise ValidationError("Rejected readings cannot transition to another status.")

        if locked.status == MeterReading.Status.APPROVED:
            raise ValidationError("Approved readings cannot transition to another status.")

        old_status = locked.status
        locked.status = MeterReading.Status.HELD
        locked.reviewed_by = supervisor
        locked.reviewed_at = timezone.now()
        locked.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "updated_at",
            ]
        )
        reading.status = locked.status
        reading.reviewed_by = locked.reviewed_by
        reading.reviewed_at = locked.reviewed_at

        AuditLog.objects.create(
            actor=supervisor,
            action="hold_reading",
            target_type="billing.MeterReading",
            target_id=locked.pk,
            reason=reason or "Held reading for verification.",
            old_snapshot={"status": old_status},
            new_snapshot={
                "status": locked.status,
                "reviewed_by": supervisor.username,
                "reviewed_at": locked.reviewed_at.isoformat(),
            },
        )
        return locked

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

        locked = MeterReading.objects.select_for_update().get(pk=reading.pk)

        if locked.status == MeterReading.Status.REJECTED:
            raise ValidationError("Reading is already rejected.")

        if locked.status == MeterReading.Status.APPROVED:
            raise ValidationError("Approved readings cannot transition to another status.")

        old_status = locked.status
        locked.status = MeterReading.Status.REJECTED
        locked.reviewed_by = supervisor
        locked.reviewed_at = timezone.now()
        locked.rejection_reason = reason.strip()
        locked.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "rejection_reason",
                "updated_at",
            ]
        )
        reading.status = locked.status
        reading.reviewed_by = locked.reviewed_by
        reading.reviewed_at = locked.reviewed_at
        reading.rejection_reason = locked.rejection_reason

        AuditLog.objects.create(
            actor=supervisor,
            action="reject_reading",
            target_type="billing.MeterReading",
            target_id=locked.pk,
            reason=reason.strip(),
            old_snapshot={"status": old_status},
            new_snapshot={
                "status": locked.status,
                "reviewed_by": supervisor.username,
                "reviewed_at": locked.reviewed_at.isoformat(),
                "rejection_reason": locked.rejection_reason,
            },
        )
        return locked

    @staticmethod
    def _extract_reading_ids(readings) -> list[int]:
        if hasattr(readings, "values_list"):
            return list(readings.values_list("pk", flat=True))
        return [r.pk if isinstance(r, MeterReading) else int(r) for r in readings]

    @classmethod
    @transaction.atomic
    def bulk_approve_readings(
        cls,
        readings,
        supervisor,
        notes: str = "",
        check_permission: bool = True,
    ) -> BulkReviewResult:
        """Transactionally approve eligible Pending/Held readings without image disk reads."""
        if check_permission and not is_supervisor_or_admin(supervisor):
            raise PermissionDenied("Only supervisors or administrators can approve readings.")

        reading_ids = cls._extract_reading_ids(readings)
        if not reading_ids:
            return BulkReviewResult(updated_count=0)

        locked = list(
            MeterReading.objects.select_for_update()
            .filter(pk__in=reading_ids)
            .order_by("pk")
            .only("id", "status", "is_abnormal")
        )

        eligible: list[tuple[int, str]] = []
        skipped_abnormal = 0
        skipped = 0
        for r in locked:
            if r.status in (MeterReading.Status.APPROVED, MeterReading.Status.REJECTED):
                skipped += 1
                continue
            if r.status == MeterReading.Status.PENDING and r.is_abnormal and not notes:
                skipped_abnormal += 1
                continue
            eligible.append((r.pk, r.status))

        if eligible:
            now = timezone.now()
            eligible_ids = [pk for pk, _ in eligible]
            MeterReading.objects.filter(pk__in=eligible_ids).update(
                status=MeterReading.Status.APPROVED,
                reviewed_by=supervisor,
                reviewed_at=now,
                updated_at=now,
            )
            AuditLog.objects.bulk_create(
                [
                    AuditLog(
                        actor=supervisor,
                        action="approve_reading",
                        target_type="billing.MeterReading",
                        target_id=pk,
                        reason=notes or "Approved meter reading.",
                        old_snapshot={"status": old_status},
                        new_snapshot={
                            "status": MeterReading.Status.APPROVED,
                            "reviewed_by": supervisor.username,
                            "reviewed_at": now.isoformat(),
                        },
                    )
                    for pk, old_status in eligible
                ]
            )

        return BulkReviewResult(
            updated_count=len(eligible),
            skipped_abnormal_count=skipped_abnormal,
            skipped_count=skipped,
        )

    @classmethod
    @transaction.atomic
    def bulk_hold_readings(
        cls,
        readings,
        supervisor,
        reason: str = "",
        check_permission: bool = True,
    ) -> BulkReviewResult:
        """Transactionally hold Pending readings for verification without image disk reads."""
        if check_permission and not is_supervisor_or_admin(supervisor):
            raise PermissionDenied("Only supervisors or administrators can hold readings.")

        reading_ids = cls._extract_reading_ids(readings)
        if not reading_ids:
            return BulkReviewResult(updated_count=0)

        locked = list(
            MeterReading.objects.select_for_update()
            .filter(pk__in=reading_ids)
            .order_by("pk")
            .only("id", "status")
        )

        eligible: list[tuple[int, str]] = []
        skipped = 0
        for r in locked:
            if r.status != MeterReading.Status.PENDING:
                skipped += 1
                continue
            eligible.append((r.pk, r.status))

        if eligible:
            now = timezone.now()
            eligible_ids = [pk for pk, _ in eligible]
            MeterReading.objects.filter(pk__in=eligible_ids).update(
                status=MeterReading.Status.HELD,
                reviewed_by=supervisor,
                reviewed_at=now,
                updated_at=now,
            )
            AuditLog.objects.bulk_create(
                [
                    AuditLog(
                        actor=supervisor,
                        action="hold_reading",
                        target_type="billing.MeterReading",
                        target_id=pk,
                        reason=reason or "Held reading for verification.",
                        old_snapshot={"status": old_status},
                        new_snapshot={
                            "status": MeterReading.Status.HELD,
                            "reviewed_by": supervisor.username,
                            "reviewed_at": now.isoformat(),
                        },
                    )
                    for pk, old_status in eligible
                ]
            )

        return BulkReviewResult(updated_count=len(eligible), skipped_count=skipped)

    @classmethod
    @transaction.atomic
    def bulk_reject_readings(
        cls,
        readings,
        supervisor,
        reason: str,
        check_permission: bool = True,
    ) -> BulkReviewResult:
        """Transactionally reject Pending/Held readings without image disk reads."""
        if check_permission and not is_supervisor_or_admin(supervisor):
            raise PermissionDenied("Only supervisors or administrators can reject readings.")

        if not reason or not reason.strip():
            raise ValidationError("A reason is required when rejecting a meter reading.")

        cleaned_reason = reason.strip()
        reading_ids = cls._extract_reading_ids(readings)
        if not reading_ids:
            return BulkReviewResult(updated_count=0)

        locked = list(
            MeterReading.objects.select_for_update()
            .filter(pk__in=reading_ids)
            .order_by("pk")
            .only("id", "status")
        )

        eligible: list[tuple[int, str]] = []
        skipped = 0
        for r in locked:
            if r.status not in (MeterReading.Status.PENDING, MeterReading.Status.HELD):
                skipped += 1
                continue
            eligible.append((r.pk, r.status))

        if eligible:
            now = timezone.now()
            eligible_ids = [pk for pk, _ in eligible]
            MeterReading.objects.filter(pk__in=eligible_ids).update(
                status=MeterReading.Status.REJECTED,
                reviewed_by=supervisor,
                reviewed_at=now,
                rejection_reason=cleaned_reason,
                updated_at=now,
            )
            AuditLog.objects.bulk_create(
                [
                    AuditLog(
                        actor=supervisor,
                        action="reject_reading",
                        target_type="billing.MeterReading",
                        target_id=pk,
                        reason=cleaned_reason,
                        old_snapshot={"status": old_status},
                        new_snapshot={
                            "status": MeterReading.Status.REJECTED,
                            "reviewed_by": supervisor.username,
                            "reviewed_at": now.isoformat(),
                            "rejection_reason": cleaned_reason,
                        },
                    )
                    for pk, old_status in eligible
                ]
            )

        return BulkReviewResult(updated_count=len(eligible), skipped_count=skipped)
