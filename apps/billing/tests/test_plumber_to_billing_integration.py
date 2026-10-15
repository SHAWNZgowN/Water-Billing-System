import io
import uuid
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.admin.sites import site
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, RequestFactory
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient

from apps.billing.admin import MeterReadingAdmin
from apps.billing.models import (
    AuditLog,
    Bill,
    MeterReading,
    ReadingImportBatch,
)
from apps.billing.services import (
    BillingService,
    PaymentService,
    ReadingImportService,
    ReadingReviewService,
)
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    AdministratorUserFactory,
    BillingClerkUserFactory,
    CashierUserFactory,
    MeterFactory,
    PlumberUserFactory,
    RouteAssignmentFactory,
    RouteFactory,
    RouteStopFactory,
    SupervisorUserFactory,
    TariffBracketFactory,
    TariffFactory,
    WaterAccountFactory,
)


def _assign_reader(plumber, account, meter, periods):
    route = RouteFactory()
    RouteStopFactory(route=route, account=account, meter=meter, sequence=1)
    for period in periods:
        RouteAssignmentFactory(route=route, reader=plumber, billing_period=period)
    return route


def create_test_image(format="JPEG", size=(100, 100), color="blue", filename=None):
    """Generate in-memory valid image file for testing."""
    ext = "jpg" if format.upper() == "JPEG" else format.lower()
    if filename is None:
        filename = f"test_meter.{ext}"
    buffer = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buffer, format=format)
    buffer.seek(0)
    return SimpleUploadedFile(
        filename,
        buffer.getvalue(),
        content_type=f"image/{format.lower()}",
    )


@pytest.fixture
def plumber():
    return PlumberUserFactory(username="plumber_joe")


@pytest.fixture
def other_plumber():
    return PlumberUserFactory(username="plumber_other")


@pytest.fixture
def supervisor():
    return SupervisorUserFactory(username="supervisor_sarah")


@pytest.fixture
def billing_clerk():
    return BillingClerkUserFactory(username="clerk_clara")


@pytest.fixture
def administrator():
    return AdministratorUserFactory(username="admin_adam")


@pytest.fixture
def cashier():
    return CashierUserFactory(username="cashier_carl")


@pytest.fixture
def plumber_client(plumber):
    client = APIClient()
    token_resp = client.post(
        reverse("token-obtain-pair"),
        {"username": "plumber_joe", "password": "testpass123"},
        format="json",
    )
    assert token_resp.status_code == status.HTTP_200_OK
    access_token = token_resp.json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    return client


@pytest.fixture
def other_plumber_client(other_plumber):
    client = APIClient()
    token_resp = client.post(
        reverse("token-obtain-pair"),
        {"username": "plumber_other", "password": "testpass123"},
        format="json",
    )
    assert token_resp.status_code == status.HTTP_200_OK
    access_token = token_resp.json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    return client


@pytest.fixture
def cashier_client(cashier):
    client = APIClient()
    token_resp = client.post(
        reverse("token-obtain-pair"),
        {"username": "cashier_carl", "password": "testpass123"},
        format="json",
    )
    assert token_resp.status_code == status.HTTP_200_OK
    access_token = token_resp.json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    return client


@pytest.fixture
def billing_setup(db, plumber):
    """Sets up classification, progressive tariff, account, and meter."""
    classification = AccountClassificationFactory(name="Residential Standard")
    tariff = TariffFactory(
        classification=classification,
        name="Residential 2026-Q1",
        base_charge=Decimal("50.00"),
        effective_date=date(2026, 1, 1),
        end_date=None,
    )
    # Tier 1: 0 - 10 m³ @ 15.00
    TariffBracketFactory(
        tariff=tariff,
        tier_order=1,
        lower_bound=Decimal("0.000"),
        upper_bound=Decimal("10.000"),
        rate=Decimal("15.00"),
    )
    # Tier 2: 10 - 20 m³ @ 25.00
    TariffBracketFactory(
        tariff=tariff,
        tier_order=2,
        lower_bound=Decimal("10.000"),
        upper_bound=Decimal("20.000"),
        rate=Decimal("25.00"),
    )
    # Tier 3: 20+ m³ @ 40.00
    TariffBracketFactory(
        tariff=tariff,
        tier_order=3,
        lower_bound=Decimal("20.000"),
        upper_bound=None,
        rate=Decimal("40.00"),
    )

    account = WaterAccountFactory(
        account_number="ACC-PLUMBER-001",
        classification=classification,
    )
    meter = MeterFactory(
        serial_number="MTR-PLUMBER-001",
        account=account,
        initial_reading=Decimal("10.000"),
        is_active=True,
    )
    _assign_reader(
        plumber,
        account,
        meter,
        [f"2026-{m:02d}" for m in range(1, 13)],
    )
    return {
        "classification": classification,
        "tariff": tariff,
        "account": account,
        "meter": meter,
    }


@pytest.mark.django_db
class TestPlumberToBillingIntegrationE2E:
    """Comprehensive test suite for Issue #20:
    Integrate plumber API readings with review and official billing.
    """

    def test_e2e_json_reading_submission_to_billing_and_payment(
        self,
        plumber_client,
        billing_setup,
        plumber,
        supervisor,
        billing_clerk,
        cashier,
    ):
        """Full happy path:
        1. Plumber submits reading via API (JSON without image).
        2. Reading appears as Pending in database and Admin.
        3. Traceable metadata (submitting plumber, UUID, readings, consumption, abnormal flag).
        4. Supervisor approves reading through existing Admin changelist action.
        5. Billing Clerk generates official Bill through existing BillingService / Admin action.
        6. Bill is server-calculated with tariff snapshot and non-duplicate.
        7. Cashier posts payment settling the Bill.
        8. AuditLog entries trace each lifecycle event.
        """
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = uuid.uuid4()
        period = "2026-04"

        # -------------------------------------------------------------
        # Step 1: Plumber submits reading via API (JSON)
        # -------------------------------------------------------------
        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": period,
            "reading_date": "2026-04-15",
            "current_reading": "25.000",
            "remarks": "Clean and legible dial",
            "client_submission_id": str(sub_uuid),
        }
        submit_url = reverse("plumber-submission")
        resp = plumber_client.post(submit_url, payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()

        # Reading created as Pending with server-calculated preview
        assert data["status"] == "pending"
        assert Decimal(data["previous_reading"]) == Decimal("10.000")
        assert Decimal(data["consumption"]) == Decimal("15.000")
        assert data["is_abnormal"] is False
        # Expected calculation: Base 50 + (10 * 15) + (5 * 25) = 50 + 150 + 125 = 325.00
        assert Decimal(data["estimated_amount"]) == Decimal("325.00")
        assert data.get("meter_image") is None

        # Verify NO Bill was created at submission time
        assert Bill.objects.count() == 0

        reading = MeterReading.objects.get(pk=data["reading_id"])
        assert reading.status == MeterReading.Status.PENDING
        assert reading.submitting_user == plumber
        assert reading.client_submission_id == sub_uuid
        assert reading.batch is None
        assert reading.is_billable is False

        # -------------------------------------------------------------
        # Step 2: Traceability in Admin list and detail views
        # -------------------------------------------------------------
        admin_client = Client()
        admin_client.force_login(supervisor)

        # 2a. Changelist view
        changelist_url = reverse("admin:billing_meterreading_changelist")
        cl_resp = admin_client.get(changelist_url)
        assert cl_resp.status_code == 200
        content_str = cl_resp.content.decode("utf-8")
        assert account.account_number in content_str
        assert meter.serial_number in content_str
        assert "Pending" in content_str
        assert plumber.username in content_str

        # 2b. Detail view
        change_url = reverse("admin:billing_meterreading_change", args=[reading.pk])
        detail_resp = admin_client.get(change_url)
        assert detail_resp.status_code == 200
        detail_str = detail_resp.content.decode("utf-8")
        assert account.account_number in detail_str
        assert meter.serial_number in detail_str
        assert str(sub_uuid) in detail_str
        assert plumber.username in detail_str
        assert "25.000" in detail_str
        assert "15.000" in detail_str
        assert "Clean and legible dial" in detail_str
        # Displays "No meter image uploaded." or "No image"
        assert "No meter image uploaded" in detail_str or "No image" in detail_str

        # -------------------------------------------------------------
        # Step 3: Supervisor approves reading through existing Admin workflow
        # -------------------------------------------------------------
        approve_resp = admin_client.post(
            changelist_url,
            {
                "action": "approve_selected_readings",
                "_selected_action": [reading.pk],
            },
            follow=True,
        )
        assert approve_resp.status_code == 200
        reading.refresh_from_db()
        assert reading.status == MeterReading.Status.APPROVED
        assert reading.reviewed_by == supervisor
        assert reading.reviewed_at is not None
        assert reading.is_billable is True

        # AuditLog for approval
        approval_audit = AuditLog.objects.filter(
            action="approve_reading",
            target_type="billing.MeterReading",
            target_id=reading.pk,
            actor=supervisor,
        ).first()
        assert approval_audit is not None
        assert approval_audit.old_snapshot == {"status": MeterReading.Status.PENDING}
        assert approval_audit.new_snapshot["status"] == MeterReading.Status.APPROVED

        # -------------------------------------------------------------
        # Step 4: Billing Clerk generates Bill through existing workflow
        # -------------------------------------------------------------
        clerk_client = Client()
        clerk_client.force_login(billing_clerk)

        # 4a. Via changelist action generate_bills_for_selected_readings
        bill_action_resp = clerk_client.post(
            changelist_url,
            {
                "action": "generate_bills_for_selected_readings",
                "_selected_action": [reading.pk],
            },
            follow=True,
        )
        assert bill_action_resp.status_code == 200

        # Verify Bill created
        bill = Bill.objects.filter(account=account, billing_period=period).first()
        assert bill is not None
        assert bill.reading == reading
        assert bill.current_reading == Decimal("25.000")
        assert bill.previous_reading == Decimal("10.000")
        assert bill.consumption == Decimal("15.000")
        assert bill.amount == Decimal("325.00")
        assert bill.issuing_user == billing_clerk
        assert bill.payment_status == Bill.PaymentStatus.UNPAID
        assert bill.tariff == billing_setup["tariff"]
        assert "brackets" in bill.tariff_snapshot and "tariff_id" in bill.tariff_snapshot
        assert bill.tariff_snapshot["base_charge"] == "50.00"

        # AuditLog for bill generation
        bill_audit = AuditLog.objects.filter(
            action="generate_bill",
            target_type="billing.Bill",
            target_id=bill.pk,
            actor=billing_clerk,
        ).first()
        assert bill_audit is not None
        assert bill_audit.new_snapshot["amount"] == "325.00"

        # -------------------------------------------------------------
        # Step 5: Idempotency - cannot create duplicate bill
        # -------------------------------------------------------------
        gen_result = BillingService.generate_bills_for_period(
            billing_period=period,
            user=billing_clerk,
        )
        assert gen_result.created_count == 0
        assert gen_result.skipped_count >= 1
        assert Bill.objects.filter(account=account, billing_period=period).count() == 1

        # -------------------------------------------------------------
        # Step 6: Payment Posting & Balance Settled
        # -------------------------------------------------------------
        payment = PaymentService.post_payment(
            bill=bill,
            amount=Decimal("325.00"),
            receipt_number="OR-PLUMBER-001",
            user=cashier,
            payment_date=date(2026, 4, 20),
            remarks="Paid in full at counter",
        )
        assert payment.pk is not None
        bill.refresh_from_db()
        assert bill.payment_status == Bill.PaymentStatus.PAID
        assert bill.remaining_balance == Decimal("0.00")
        account.refresh_from_db()
        assert account.balance == Decimal("0.00")

    def test_e2e_multipart_reading_with_image_submission_and_secure_inspection(
        self,
        plumber_client,
        billing_setup,
        plumber,
        supervisor,
        billing_clerk,
    ):
        """Full path with image upload:
        1. Plumber submits reading with JPEG photograph evidence.
        2. Reading stored with secure unguessable image path.
        3. Admin change view renders secure inspection thumbnail and link.
        4. Supervisor with admin session can view the image via secure streaming view.
        5. Supervisor approves reading.
        6. Billing Clerk generates Bill.
        """
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())
        period = "2026-05"
        test_img = create_test_image(format="JPEG", filename="dial_reading.jpg")

        # 1. Multipart submission
        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": period,
            "reading_date": "2026-05-15",
            "current_reading": "20.000",
            "remarks": "Dial photographed",
            "client_submission_id": sub_uuid,
            "meter_image": test_img,
        }
        url = reverse("plumber-submission")
        resp = plumber_client.post(url, payload, format="multipart")
        assert resp.status_code == status.HTTP_201_CREATED
        reading_id = resp.json()["reading_id"]

        reading = MeterReading.objects.get(pk=reading_id)
        try:
            assert reading.meter_image
            assert reading.meter_image.name.startswith("meter_readings/")
            assert reading.status == MeterReading.Status.PENDING

            # 2. Admin change form displays secure inspection link
            admin_client = Client()
            admin_client.force_login(supervisor)
            change_url = reverse("admin:billing_meterreading_change", args=[reading.pk])
            detail_resp = admin_client.get(change_url)
            assert detail_resp.status_code == 200
            detail_html = detail_resp.content.decode("utf-8")

            # Check that inspection URL pointing to plumber-reading-image is rendered
            image_stream_url = reverse("plumber-reading-image", kwargs={"reading_id": reading.pk})
            assert image_stream_url in detail_html
            assert "Inspect Meter Image" in detail_html

            # 3. Supervisor can inspect image using session authentication
            img_resp = admin_client.get(image_stream_url)
            assert img_resp.status_code == 200
            assert img_resp.headers.get("X-Content-Type-Options") == "nosniff"
            assert img_resp.headers.get("Content-Disposition") == "inline"
            assert img_resp.headers.get("Content-Type") in ("image/jpeg", "image/jpg")
            img_resp.close()

            # 4. Supervisor approves reading
            ReadingReviewService.approve_reading(reading, supervisor)
            reading.refresh_from_db()
            assert reading.status == MeterReading.Status.APPROVED

            # 5. Billing clerk generates bill
            bill = BillingService.generate_bill_for_reading(reading, billing_clerk)
            assert bill is not None
            assert bill.reading == reading
            assert bill.amount > 0
        finally:
            if reading.meter_image:
                reading.meter_image.storage.delete(reading.meter_image.name)


@pytest.mark.django_db
class TestNegativeBillingNonApprovedStates:
    """Rigorous negative tests verifying that billing clerks cannot generate Bills
    from any non-Approved API-created readings.
    """

    def test_cannot_bill_pending_api_reading(
        self,
        plumber_client,
        billing_setup,
        billing_clerk,
    ):
        """Pending API-created reading cannot be billed by period service, individual
        service, direct model creation, or admin action.
        """
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        period = "2026-06"

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": period,
            "reading_date": "2026-06-15",
            "current_reading": "20.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        reading = MeterReading.objects.get(pk=resp.json()["reading_id"])
        assert reading.status == MeterReading.Status.PENDING

        # 1. Period generation returns 0 created
        res = BillingService.generate_bills_for_period(billing_period=period, user=billing_clerk)
        assert res.created_count == 0
        assert Bill.objects.count() == 0

        # 2. Individual service raises ValidationError
        with pytest.raises(
            ValidationError, match="Only Approved readings are eligible for billing"
        ):
            BillingService.generate_bill_for_reading(reading, billing_clerk)

        # 3. Direct model creation clean() raises ValidationError
        bill = Bill(
            bill_number=f"BIL-{period}-{account.account_number}",
            account=account,
            reading=reading,
            tariff=billing_setup["tariff"],
            billing_period=period,
            current_reading=reading.current_reading,
            previous_reading=reading.previous_reading,
            consumption=reading.consumption,
            amount=Decimal("200.00"),
            tariff_snapshot={},
            issuing_user=billing_clerk,
        )
        with pytest.raises(ValidationError) as exc:
            bill.full_clean()
        assert "Only Approved meter readings can be used to generate bills" in str(exc.value)

        # 4. Admin action skips non-approved reading
        rf = RequestFactory()
        req = rf.post("/admin/billing/meterreading/")
        req.user = billing_clerk
        messages_sent = []
        model_admin = MeterReadingAdmin(MeterReading, site)
        model_admin.message_user = lambda r, msg, level=None: messages_sent.append(msg)
        model_admin.generate_bills_for_selected_readings(
            req, MeterReading.objects.filter(pk=reading.pk)
        )
        assert Bill.objects.count() == 0
        assert any("Skipped 1 non-approved reading" in msg for msg in messages_sent)

    def test_cannot_bill_held_api_reading(
        self,
        plumber_client,
        billing_setup,
        supervisor,
        billing_clerk,
    ):
        """An abnormal API-created reading placed on Hold cannot be billed.
        Once supervisor approves after investigation, it becomes billable.
        """
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        period = "2026-07"

        # Plumber submits high reading (> 50 m³ threshold -> abnormal)
        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": period,
            "reading_date": "2026-07-15",
            "current_reading": "90.000",  # Consumption: 80 m³
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        reading = MeterReading.objects.get(pk=resp.json()["reading_id"])
        assert reading.is_abnormal is True

        # Supervisor cannot directly approve abnormal reading without notes
        with pytest.raises(ValidationError, match="Abnormal readings cannot be approved directly"):
            ReadingReviewService.approve_reading(reading, supervisor)

        # Supervisor places reading on Hold
        held_reading = ReadingReviewService.hold_reading(
            reading, supervisor, reason="Excessive consumption; field audit required"
        )
        assert held_reading.status == MeterReading.Status.HELD
        assert held_reading.rejection_reason == "Excessive consumption; field audit required"

        # Billing clerk cannot bill held reading
        res = BillingService.generate_bills_for_period(billing_period=period, user=billing_clerk)
        assert res.created_count == 0
        with pytest.raises(ValidationError, match="Only Approved readings are eligible"):
            BillingService.generate_bill_for_reading(held_reading, billing_clerk)

        # Supervisor completes investigation and approves with notes
        approved_reading = ReadingReviewService.approve_reading(
            held_reading, supervisor, notes="Field audit verified commercial car-washing activity"
        )
        assert approved_reading.status == MeterReading.Status.APPROVED
        assert approved_reading.is_billable is True

        # Now Billing Clerk CAN generate the bill
        bill = BillingService.generate_bill_for_reading(approved_reading, billing_clerk)
        assert bill is not None
        assert bill.consumption == Decimal("80.000")
        assert bill.reading == approved_reading

    def test_cannot_bill_rejected_api_reading(
        self,
        plumber_client,
        billing_setup,
        supervisor,
        billing_clerk,
    ):
        """A rejected API-created reading cannot be billed, and cannot transition
        to any other status.
        """
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        period = "2026-08"

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": period,
            "reading_date": "2026-08-15",
            "current_reading": "25.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        reading = MeterReading.objects.get(pk=resp.json()["reading_id"])

        # Rejection requires reason
        with pytest.raises(ValidationError, match="A reason is required"):
            ReadingReviewService.reject_reading(reading, supervisor, reason="")

        # Supervisor rejects reading with reason
        rejected = ReadingReviewService.reject_reading(
            reading, supervisor, reason="Meter serial mismatch with site photo"
        )
        assert rejected.status == MeterReading.Status.REJECTED
        assert rejected.is_billable is False

        # Billing clerk cannot bill rejected reading
        res = BillingService.generate_bills_for_period(billing_period=period, user=billing_clerk)
        assert res.created_count == 0
        with pytest.raises(ValidationError, match="Only Approved readings are eligible"):
            BillingService.generate_bill_for_reading(rejected, billing_clerk)

        # Terminal state: cannot transition to approved or held
        with pytest.raises(ValidationError, match="Rejected readings cannot transition"):
            ReadingReviewService.approve_reading(rejected, supervisor)
        with pytest.raises(ValidationError, match="Rejected readings cannot transition"):
            ReadingReviewService.hold_reading(rejected, supervisor, reason="Try hold")


@pytest.mark.django_db
class TestSecurityRoleBoundariesAndImageAccess:
    """Security tests reviewing role escalation, object-level data exposure,
    meter-image access control, and staff-only field protection.
    """

    def test_plumber_cannot_perform_staff_operations(
        self,
        plumber_client,
        plumber,
        billing_setup,
    ):
        """Plumbers must not be able to approve readings, hold readings, reject readings,
        generate bills, post payments, or alter submitted readings.
        """
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        # Create reading via API
        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-09",
            "reading_date": "2026-09-15",
            "current_reading": "20.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        reading = MeterReading.objects.get(pk=resp.json()["reading_id"])

        # 1. Plumber cannot approve
        with pytest.raises(PermissionDenied):
            ReadingReviewService.approve_reading(reading, plumber)

        # 2. Plumber cannot hold
        with pytest.raises(PermissionDenied):
            ReadingReviewService.hold_reading(reading, plumber, reason="Attempt hold")

        # 3. Plumber cannot reject
        with pytest.raises(PermissionDenied):
            ReadingReviewService.reject_reading(reading, plumber, reason="Attempt reject")

        # 4. Plumber cannot generate bills
        with pytest.raises(PermissionDenied):
            BillingService.generate_bills_for_period("2026-09", plumber)

        # 5. Plumber cannot post payments via API
        payment_url = reverse("payment-list")
        pay_resp = plumber_client.post(
            payment_url,
            {"bill": 1, "amount": "100.00", "receipt_number": "OR-HACK-1"},
            format="json",
        )
        assert pay_resp.status_code == status.HTTP_403_FORBIDDEN

        # 6. Plumber cannot alter existing reading (PUT/PATCH/DELETE)
        put_resp = plumber_client.put(
            reverse("plumber-submission"),
            payload,
            format="json",
        )
        assert put_resp.status_code == status.HTTP_405_METHOD_NOT_ALLOWED

        patch_resp = plumber_client.patch(
            reverse("plumber-readings"),
            payload,
            format="json",
        )
        assert patch_resp.status_code == status.HTTP_405_METHOD_NOT_ALLOWED

        # 7. Plumber cannot access Django Admin
        admin_client = Client()
        admin_client.force_login(plumber)
        admin_resp = admin_client.get(reverse("admin:billing_meterreading_changelist"))
        assert admin_resp.status_code in (302, 403)

    def test_image_access_control_and_isolation(
        self,
        billing_setup,
        plumber,
        other_plumber_client,
        cashier_client,
        supervisor,
        administrator,
    ):
        """Verifies strict image access control:
        - Anonymous users: 401 Unauthorized
        - Other plumbers: 403 Forbidden
        - Cashiers: 403 Forbidden
        - Submitting plumber: 200 OK
        - Supervisors and Administrators: 200 OK
        """
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        test_img = create_test_image(format="JPEG")
        reading = MeterReading.objects.create(
            account=account,
            meter=meter,
            billing_period="2026-10",
            reading_date=date(2026, 10, 15),
            current_reading=Decimal("20.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("10.000"),
            submitting_user=plumber,
            meter_image=test_img,
        )

        try:
            image_url = reverse("plumber-reading-image", kwargs={"reading_id": reading.pk})

            # 1. Anonymous -> 401
            anon_client = APIClient()
            anon_resp = anon_client.get(image_url)
            assert anon_resp.status_code == status.HTTP_401_UNAUTHORIZED

            # 2. Other plumber -> 403
            other_p_resp = other_plumber_client.get(image_url)
            assert other_p_resp.status_code == status.HTTP_403_FORBIDDEN

            # 3. Cashier -> 403
            cashier_resp = cashier_client.get(image_url)
            assert cashier_resp.status_code == status.HTTP_403_FORBIDDEN

            # 4. Submitting plumber -> 200
            plumber_client = APIClient()
            token_resp = plumber_client.post(
                reverse("token-obtain-pair"),
                {"username": plumber.username, "password": "testpass123"},
                format="json",
            )
            plumber_client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_resp.json()['access']}")
            own_resp = plumber_client.get(image_url)
            assert own_resp.status_code == status.HTTP_200_OK
            own_resp.close()

            # 5. Supervisor (Session Auth) -> 200
            sup_client = Client()
            sup_client.force_login(supervisor)
            sup_resp = sup_client.get(image_url)
            assert sup_resp.status_code == status.HTTP_200_OK
            sup_resp.close()

            # 6. Administrator (Session Auth) -> 200
            adm_client = Client()
            adm_client.force_login(administrator)
            adm_resp = adm_client.get(image_url)
            assert adm_resp.status_code == status.HTTP_200_OK
            adm_resp.close()
        finally:
            if reading.meter_image:
                reading.meter_image.close()
                reading.meter_image.storage.delete(reading.meter_image.name)

    def test_api_responses_do_not_reveal_staff_only_fields(
        self,
        plumber_client,
        billing_setup,
    ):
        """API responses must remain a clean preview boundary and not reveal staff-only
        fields such as reviewed_by, reviewed_at, rejection_reason, customer balance,
        customer PII, or internal notes.
        """
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-03",
            "reading_date": "2026-03-15",
            "current_reading": "20.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()

        # Staff-only fields must NOT be in the API response
        assert "reviewed_by" not in data
        assert "reviewed_at" not in data
        assert "rejection_reason" not in data
        assert "batch" not in data
        assert "batch_id" not in data
        assert "canonical_payload_hash" not in data
        assert "balance" not in data
        assert "total_billed" not in data
        assert "total_paid" not in data
        assert "customer" not in data
        assert "customer_name" not in data

    def test_audit_records_traceability_across_lifecycle(
        self,
        plumber_client,
        billing_setup,
        plumber,
        supervisor,
        billing_clerk,
    ):
        """Submission, disposition, and Bill-generation audit records identify the responsible
        user and preserve before/after state accurately.
        """
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        period = "2026-02"
        sub_uuid = uuid.uuid4()

        # 1. Submit
        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": period,
            "reading_date": "2026-02-15",
            "current_reading": "25.000",
            "client_submission_id": str(sub_uuid),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        reading_id = resp.json()["reading_id"]
        reading = MeterReading.objects.get(pk=reading_id)

        submit_audit = AuditLog.objects.filter(
            action="submit_reading",
            target_id=reading_id,
            actor=plumber,
        ).first()
        assert submit_audit is not None
        assert submit_audit.new_snapshot["client_submission_id"] == str(sub_uuid)
        assert submit_audit.new_snapshot["status"] == "pending"

        # 2. Approve
        ReadingReviewService.approve_reading(
            reading, supervisor, notes="Approved year-end reading"
        )
        approve_audit = AuditLog.objects.filter(
            action="approve_reading",
            target_id=reading_id,
            actor=supervisor,
        ).first()
        assert approve_audit is not None
        assert approve_audit.old_snapshot == {"status": "pending"}
        assert approve_audit.new_snapshot["status"] == "approved"
        assert approve_audit.new_snapshot["reviewed_by"] == supervisor.username

        # 3. Generate Bill
        bill = BillingService.generate_bill_for_reading(reading, billing_clerk)
        bill_audit = AuditLog.objects.filter(
            action="generate_bill",
            target_id=bill.pk,
            actor=billing_clerk,
        ).first()
        assert bill_audit is not None
        assert bill_audit.new_snapshot["bill_number"] == bill.bill_number
        assert bill_audit.new_snapshot["issuing_user"] == billing_clerk.username
        assert bill_audit.new_snapshot["billing_period"] == period

    def test_existing_csv_workflow_and_admin_behave_unchanged(
        self,
        billing_setup,
        supervisor,
        billing_clerk,
    ):
        """Ensures that existing CSV offline import batches and existing Admin workflows
        continue to behave completely unchanged.
        """
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        period = "2026-01"

        csv_bytes = (
            "account_number,meter_serial_number,billing_period,reading_date,current_reading\n"
            f"{account.account_number},{meter.serial_number},{period},2026-01-15,30.000\n"
        ).encode("utf-8")

        # 1. Preview
        batch = ReadingImportService.preview_import(
            io.BytesIO(csv_bytes), "csv_regression_test.csv", supervisor
        )
        assert batch.status == ReadingImportBatch.Status.PREVIEWED
        assert batch.valid_rows_count == 1

        # 2. Confirm
        ReadingImportService.confirm_import(batch, supervisor)
        batch.refresh_from_db()
        assert batch.status == ReadingImportBatch.Status.CONFIRMED

        csv_reading = MeterReading.objects.get(batch=batch)
        assert csv_reading.batch == batch
        assert csv_reading.client_submission_id is None
        assert csv_reading.status == MeterReading.Status.PENDING

        # 3. Approve via admin action
        rf = RequestFactory()
        req = rf.post("/admin/billing/meterreading/")
        req.user = supervisor
        messages_sent = []
        model_admin = MeterReadingAdmin(MeterReading, site)
        model_admin.message_user = lambda r, msg, level=None: messages_sent.append(msg)
        model_admin.approve_selected_readings(req, MeterReading.objects.filter(pk=csv_reading.pk))

        csv_reading.refresh_from_db()
        assert csv_reading.status == MeterReading.Status.APPROVED

        # 4. Generate bill
        bill = BillingService.generate_bill_for_reading(csv_reading, billing_clerk)
        assert bill is not None
        assert bill.reading == csv_reading
        assert bill.consumption == Decimal("20.000")
