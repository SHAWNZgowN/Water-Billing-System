"""Unit and integration tests for Supervisor Disposition and ReadingReviewService.

Covers:
- Approval of normal Pending readings -> Approved + AuditLog
- Approval of previously Held readings -> Approved + AuditLog
- Holding of normal and abnormal Pending readings -> Held + AuditLog
- Rejection of readings with reason -> Rejected + AuditLog
- Rejection without reason fails
- Direct approval of abnormal Pending readings without notes fails
- Approval of abnormal Pending readings with notes/allow_abnormal succeeds
- Transitions from terminal states (Approved, Rejected) fail
- Held and Rejected readings cannot become billable (`is_billable == False`)
- Original imported values preserved after review
- Role permissions (Supervisor/Admin allowed, Billing Clerk / Cashier / non-staff denied)
- AuditLog creation for all review decisions
"""

from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.billing.models import AuditLog, MeterReading
from apps.billing.services import ReadingReviewService
from apps.billing.tests.factories import (
    BillingClerkUserFactory,
    MeterReadingFactory,
    SupervisorUserFactory,
    UserFactory,
)


@pytest.fixture
def supervisor(db):
    return SupervisorUserFactory(username="supervisor_lead")


@pytest.fixture
def clerk(db):
    return BillingClerkUserFactory(username="billing_clerk1")


@pytest.fixture
def normal_reading(db):
    return MeterReadingFactory(
        current_reading=Decimal("20.000"),
        previous_reading=Decimal("10.000"),
        consumption=Decimal("10.000"),
        is_abnormal=False,
        status=MeterReading.Status.PENDING,
    )


@pytest.fixture
def abnormal_reading(db):
    return MeterReadingFactory(
        current_reading=Decimal("100.000"),
        previous_reading=Decimal("10.000"),
        consumption=Decimal("90.000"),
        is_abnormal=True,
        status=MeterReading.Status.PENDING,
    )


@pytest.mark.django_db
class TestSupervisorApproveReading:
    def test_approve_normal_pending_reading(self, supervisor, normal_reading):
        approved = ReadingReviewService.approve_reading(
            normal_reading, supervisor, notes="Routine check ok"
        )

        assert approved.status == MeterReading.Status.APPROVED
        assert approved.reviewed_by == supervisor
        assert approved.reviewed_at is not None
        assert approved.is_billable is True

        audit = AuditLog.objects.filter(
            target_type="billing.MeterReading",
            target_id=normal_reading.pk,
            action="approve_reading",
        ).first()
        assert audit is not None
        assert audit.actor == supervisor
        assert audit.old_snapshot == {"status": MeterReading.Status.PENDING}
        assert audit.new_snapshot["status"] == MeterReading.Status.APPROVED

    def test_approve_held_reading(self, supervisor, abnormal_reading):
        # First hold the abnormal reading
        held = ReadingReviewService.hold_reading(
            abnormal_reading, supervisor, reason="Inspect leak"
        )
        assert held.status == MeterReading.Status.HELD

        # Then approve after inspection
        approved = ReadingReviewService.approve_reading(
            held, supervisor, notes="High reading verified legitimate pool filling"
        )
        assert approved.status == MeterReading.Status.APPROVED
        assert approved.is_billable is True
        assert approved.rejection_reason == "High reading verified legitimate pool filling"

    def test_approve_abnormal_pending_without_notes_raises_validation_error(
        self, supervisor, abnormal_reading
    ):
        with pytest.raises(ValidationError, match="Abnormal readings cannot be approved directly"):
            ReadingReviewService.approve_reading(abnormal_reading, supervisor)

    def test_approve_abnormal_pending_with_explicit_notes_succeeds(
        self, supervisor, abnormal_reading
    ):
        approved = ReadingReviewService.approve_reading(
            abnormal_reading, supervisor, notes="Verified customer filled swimming pool"
        )
        assert approved.status == MeterReading.Status.APPROVED
        assert approved.is_billable is True

    def test_approve_already_approved_reading_raises_validation_error(
        self, supervisor, normal_reading
    ):
        ReadingReviewService.approve_reading(normal_reading, supervisor)
        with pytest.raises(ValidationError, match="Reading is already approved"):
            ReadingReviewService.approve_reading(normal_reading, supervisor)

    def test_approve_rejected_reading_raises_validation_error(self, supervisor, normal_reading):
        ReadingReviewService.reject_reading(normal_reading, supervisor, reason="Damaged dial")
        with pytest.raises(ValidationError, match="Rejected readings cannot transition"):
            ReadingReviewService.approve_reading(normal_reading, supervisor)


@pytest.mark.django_db
class TestSupervisorHoldReading:
    def test_hold_pending_reading(self, supervisor, abnormal_reading):
        held = ReadingReviewService.hold_reading(
            abnormal_reading, supervisor, reason="Consumption spike requires verification"
        )
        assert held.status == MeterReading.Status.HELD
        assert held.reviewed_by == supervisor
        assert held.reviewed_at is not None
        assert held.rejection_reason == "Consumption spike requires verification"
        assert held.is_billable is False

        audit = AuditLog.objects.filter(
            target_type="billing.MeterReading",
            target_id=abnormal_reading.pk,
            action="hold_reading",
        ).first()
        assert audit is not None
        assert audit.actor == supervisor
        assert audit.reason == "Consumption spike requires verification"

    def test_hold_already_held_reading_raises_validation_error(self, supervisor, abnormal_reading):
        ReadingReviewService.hold_reading(abnormal_reading, supervisor, reason="Held 1")
        with pytest.raises(ValidationError, match="Reading is already held"):
            ReadingReviewService.hold_reading(abnormal_reading, supervisor, reason="Held 2")

    def test_hold_approved_reading_raises_validation_error(self, supervisor, normal_reading):
        ReadingReviewService.approve_reading(normal_reading, supervisor)
        with pytest.raises(ValidationError, match="Approved readings cannot transition"):
            ReadingReviewService.hold_reading(
                normal_reading, supervisor, reason="Hold after approval"
            )

    def test_hold_rejected_reading_raises_validation_error(self, supervisor, normal_reading):
        ReadingReviewService.reject_reading(normal_reading, supervisor, reason="Faulty meter")
        with pytest.raises(ValidationError, match="Rejected readings cannot transition"):
            ReadingReviewService.hold_reading(
                normal_reading, supervisor, reason="Hold after reject"
            )


@pytest.mark.django_db
class TestSupervisorRejectReading:
    def test_reject_reading_with_reason(self, supervisor, normal_reading):
        rejected = ReadingReviewService.reject_reading(
            normal_reading, supervisor, reason="Incorrect route photo attached"
        )
        assert rejected.status == MeterReading.Status.REJECTED
        assert rejected.reviewed_by == supervisor
        assert rejected.reviewed_at is not None
        assert rejected.rejection_reason == "Incorrect route photo attached"
        assert rejected.is_billable is False

        audit = AuditLog.objects.filter(
            target_type="billing.MeterReading",
            target_id=normal_reading.pk,
            action="reject_reading",
        ).first()
        assert audit is not None
        assert audit.actor == supervisor
        assert audit.reason == "Incorrect route photo attached"

    def test_reject_held_reading_with_reason(self, supervisor, abnormal_reading):
        ReadingReviewService.hold_reading(abnormal_reading, supervisor, reason="Investigate")
        rejected = ReadingReviewService.reject_reading(
            abnormal_reading, supervisor, reason="Confirmed meter index rolled over incorrectly"
        )
        assert rejected.status == MeterReading.Status.REJECTED
        assert rejected.is_billable is False

    def test_reject_without_reason_raises_validation_error(self, supervisor, normal_reading):
        with pytest.raises(ValidationError, match="A reason is required when rejecting"):
            ReadingReviewService.reject_reading(normal_reading, supervisor, reason="")

        with pytest.raises(ValidationError, match="A reason is required when rejecting"):
            ReadingReviewService.reject_reading(normal_reading, supervisor, reason="   ")

    def test_reject_already_rejected_reading_raises_validation_error(
        self, supervisor, normal_reading
    ):
        ReadingReviewService.reject_reading(normal_reading, supervisor, reason="Invalid index")
        with pytest.raises(ValidationError, match="Reading is already rejected"):
            ReadingReviewService.reject_reading(normal_reading, supervisor, reason="Again")

    def test_reject_approved_reading_raises_validation_error(self, supervisor, normal_reading):
        ReadingReviewService.approve_reading(normal_reading, supervisor)
        with pytest.raises(ValidationError, match="Approved readings cannot transition"):
            ReadingReviewService.reject_reading(
                normal_reading, supervisor, reason="Reject after approve"
            )


@pytest.mark.django_db
class TestDispositionPermissionsAndPreservation:
    def test_non_supervisor_denied_disposition(self, clerk, normal_reading):
        with pytest.raises(PermissionDenied):
            ReadingReviewService.approve_reading(normal_reading, clerk)

        with pytest.raises(PermissionDenied):
            ReadingReviewService.hold_reading(normal_reading, clerk, reason="Hold")

        with pytest.raises(PermissionDenied):
            ReadingReviewService.reject_reading(normal_reading, clerk, reason="Reject")

    def test_regular_user_denied_disposition(self, normal_reading):
        regular_user = UserFactory(is_staff=False)
        with pytest.raises(PermissionDenied):
            ReadingReviewService.approve_reading(normal_reading, regular_user)

    def test_original_imported_values_preserved_after_approval(self, supervisor, normal_reading):
        orig_current = normal_reading.current_reading
        orig_prev = normal_reading.previous_reading
        orig_consumption = normal_reading.consumption
        orig_period = normal_reading.billing_period

        approved = ReadingReviewService.approve_reading(normal_reading, supervisor)

        assert approved.current_reading == orig_current
        assert approved.previous_reading == orig_prev
        assert approved.consumption == orig_consumption
        assert approved.billing_period == orig_period

    def test_original_imported_values_preserved_after_rejection(self, supervisor, normal_reading):
        orig_current = normal_reading.current_reading
        orig_consumption = normal_reading.consumption

        rejected = ReadingReviewService.reject_reading(
            normal_reading, supervisor, reason="Unusable reading"
        )

        assert rejected.current_reading == orig_current
        assert rejected.consumption == orig_consumption
        assert rejected.is_billable is False

    def test_permission_helpers_with_none_or_anonymous(self):
        from django.contrib.auth.models import AnonymousUser
        from rest_framework.test import APIRequestFactory

        from apps.billing.permissions import (
            IsSupervisorOrAdministrator,
            is_admin,
            is_supervisor_or_admin,
        )

        assert is_admin(None) is False
        assert is_admin(AnonymousUser()) is False
        assert is_supervisor_or_admin(None) is False
        assert is_supervisor_or_admin(AnonymousUser()) is False

        rf = APIRequestFactory()
        perm = IsSupervisorOrAdministrator()

        req_anon = rf.get("/test")
        req_anon.user = AnonymousUser()
        assert perm.has_permission(req_anon, None) is False
