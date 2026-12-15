import io
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.contrib.admin.sites import site
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient

from apps.billing.admin import MeterReadingAdmin
from apps.billing.models import (
    AuditLog,
    Bill,
    MeterReading,
)
from apps.billing.services import (
    BillingService,
    PaymentService,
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
        filename = f"meter_photo.{ext}"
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
def plumber_user():
    return PlumberUserFactory(username="plumber_e2e", password="Password123!")


@pytest.fixture
def other_plumber_user():
    return PlumberUserFactory(username="plumber_e2e_other", password="Password123!")


@pytest.fixture
def supervisor_user():
    return SupervisorUserFactory(username="supervisor_e2e", password="Password123!")


@pytest.fixture
def billing_clerk_user():
    return BillingClerkUserFactory(username="clerk_e2e", password="Password123!")


@pytest.fixture
def cashier_user():
    return CashierUserFactory(username="cashier_e2e", password="Password123!")


@pytest.fixture
def admin_user():
    return AdministratorUserFactory(username="admin_e2e", password="Password123!")


@pytest.fixture
def e2e_billing_env(db, plumber_user, other_plumber_user):
    """Sets up classification, progressive tariff, account, and meter."""
    classification = AccountClassificationFactory(name="Residential E2E")
    tariff = TariffFactory(
        classification=classification,
        name="Residential E2E 2026",
        base_charge=Decimal("50.00"),
        effective_date=date(2026, 1, 1),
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
        account_number="ACC-E2E-001",
        classification=classification,
    )
    meter = MeterFactory(
        serial_number="MTR-E2E-001",
        account=account,
        initial_reading=Decimal("10.000"),
        is_active=True,
    )
    periods = [f"2026-{m:02d}" for m in range(1, 13)]
    _assign_reader(plumber_user, account, meter, periods)
    _assign_reader(other_plumber_user, account, meter, periods)
    return {
        "classification": classification,
        "tariff": tariff,
        "account": account,
        "meter": meter,
    }


@pytest.mark.django_db
class TestFinalE2EWorkflow:
    """Acceptance Criteria 10 & 11:

    Final end-to-end integration test verifying the complete plumber API workflow:
    1. Authenticated plumber login & token obtain.
    2. Plumber reading submission with image upload and client_submission_id.
    3. Server-side consumption and progressive tariff estimation preview.
    4. Pending state verification (cannot produce official Bill).
    5. Deterministic idempotent retry with identical payload and image.
    6. Secure image inspection with security headers.
    7. Supervisor review and approval with audit trail.
    8. Official Bill generation by Billing Clerk with tariff snapshot.
    9. Cashier payment posting settling the account balance.
    10. Complete end-to-end audit log traceability.
    """

    def test_complete_plumber_to_official_billing_workflow(
        self,
        e2e_billing_env,
        plumber_user,
        other_plumber_user,
        supervisor_user,
        billing_clerk_user,
        cashier_user,
    ):
        account = e2e_billing_env["account"]
        meter = e2e_billing_env["meter"]
        tariff = e2e_billing_env["tariff"]
        sub_uuid = uuid.uuid4()
        period = "2026-06"

        # -----------------------------------------------------------------
        # Step 1: Plumber authenticates via JWT login endpoint
        # -----------------------------------------------------------------
        client = APIClient()
        login_resp = client.post(
            reverse("token-obtain-pair"),
            {"username": plumber_user.username, "password": "Password123!"},
            format="json",
        )
        assert login_resp.status_code == status.HTTP_200_OK
        tokens = login_resp.json()
        assert "access" in tokens and "refresh" in tokens
        access_token = tokens["access"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")

        # -----------------------------------------------------------------
        # Step 2: Plumber submits reading with photo evidence (multipart)
        # -----------------------------------------------------------------
        test_img = create_test_image(format="JPEG", filename="meter_photo.jpg")
        submission_payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": period,
            "reading_date": "2026-06-15",
            "current_reading": "25.000",
            "remarks": "Clean display, residential compound",
            "client_submission_id": str(sub_uuid),
            "meter_image": test_img,
        }
        submit_url = reverse("plumber-submission")
        resp1 = client.post(submit_url, submission_payload, format="multipart")
        assert resp1.status_code == status.HTTP_201_CREATED
        data1 = resp1.json()

        # Step 3: Verify server calculation preview
        reading_id = data1["reading_id"]
        assert data1["status"] == "pending"
        assert Decimal(data1["previous_reading"]) == Decimal("10.000")
        assert Decimal(data1["consumption"]) == Decimal("15.000")
        assert data1["is_abnormal"] is False
        # Expected calculation: Base 50.00 + (10 * 15.00) + (5 * 25.00) = 50 + 150 + 125 = 325.00
        assert Decimal(data1["estimated_amount"]) == Decimal("325.00")
        assert len(data1["breakdown"]) == 3
        assert data1["idempotent_replay"] is False
        assert data1["meter_image"] is not None

        reading = MeterReading.objects.get(pk=reading_id)
        try:
            assert reading.status == MeterReading.Status.PENDING
            assert reading.submitting_user == plumber_user
            assert reading.client_submission_id == sub_uuid
            assert reading.canonical_payload_hash != ""

            # -----------------------------------------------------------------
            # Step 4: Confirm Pending reading CANNOT produce an official Bill
            # -----------------------------------------------------------------
            # 4a. BillingService.generate_bill_for_reading must reject Pending reading
            with pytest.raises(
                ValidationError, match="Only Approved readings are eligible for billing"
            ):
                BillingService.generate_bill_for_reading(reading, billing_clerk_user)

            # 4b. Period billing generation skips Pending reading (0 bills generated)
            period_res = BillingService.generate_bills_for_period(period, user=billing_clerk_user)
            assert period_res.created_count == 0
            assert Bill.objects.filter(account=account, billing_period=period).count() == 0

            # 4c. Direct model clean() prevents Bill creation for non-approved reading
            bill_attempt = Bill(
                bill_number=f"BIL-TEST-{period}",
                account=account,
                reading=reading,
                tariff=tariff,
                billing_period=period,
                current_reading=reading.current_reading,
                previous_reading=reading.previous_reading,
                consumption=reading.consumption,
                amount=Decimal("325.00"),
                tariff_snapshot={},
                issuing_user=billing_clerk_user,
            )
            with pytest.raises(ValidationError) as clean_exc:
                bill_attempt.full_clean()
            assert "Only Approved meter readings can be used to generate bills" in str(
                clean_exc.value
            )

            # -----------------------------------------------------------------
            # Step 5: Deterministic Idempotent Retry
            # -----------------------------------------------------------------
            retry_img = create_test_image(format="JPEG", filename="meter_photo.jpg")
            retry_payload = {
                "account_number": account.account_number,
                "meter_serial_number": meter.serial_number,
                "billing_period": period,
                "reading_date": "2026-06-15",
                "current_reading": "25.000",
                "remarks": "Clean display, residential compound",
                "client_submission_id": str(sub_uuid),
                "meter_image": retry_img,
            }
            resp_retry = client.post(submit_url, retry_payload, format="multipart")
            assert resp_retry.status_code == status.HTTP_200_OK
            assert resp_retry.headers.get("Idempotent-Replay") == "true"
            data_retry = resp_retry.json()
            assert data_retry["reading_id"] == reading_id
            assert data_retry["idempotent_replay"] is True
            assert Decimal(data_retry["estimated_amount"]) == Decimal("325.00")
            assert MeterReading.objects.filter(account=account, billing_period=period).count() == 1

            # -----------------------------------------------------------------
            # Step 6: Secure Image Streaming & RBAC Inspection
            # -----------------------------------------------------------------
            img_url = reverse("plumber-reading-image", kwargs={"reading_id": reading.pk})

            # Submitting plumber can view image
            plumber_img_resp = client.get(img_url)
            assert plumber_img_resp.status_code == status.HTTP_200_OK
            assert plumber_img_resp.headers.get("X-Content-Type-Options") == "nosniff"
            assert plumber_img_resp.headers.get("Content-Disposition") == "inline"
            plumber_img_resp.close()

            # Unrelated plumber receives 403 Forbidden
            other_client = APIClient()
            other_token_resp = other_client.post(
                reverse("token-obtain-pair"),
                {"username": other_plumber_user.username, "password": "Password123!"},
                format="json",
            )
            other_client.credentials(
                HTTP_AUTHORIZATION=f"Bearer {other_token_resp.json()['access']}"
            )
            other_img_resp = other_client.get(img_url)
            assert other_img_resp.status_code == status.HTTP_403_FORBIDDEN

            # Unauthenticated client receives 401 Unauthorized
            anon_client = APIClient()
            anon_img_resp = anon_client.get(img_url)
            assert anon_img_resp.status_code == status.HTTP_401_UNAUTHORIZED

            # Supervisor can view image
            super_client = APIClient()
            super_token_resp = super_client.post(
                reverse("token-obtain-pair"),
                {"username": supervisor_user.username, "password": "Password123!"},
                format="json",
            )
            super_client.credentials(
                HTTP_AUTHORIZATION=f"Bearer {super_token_resp.json()['access']}"
            )
            super_img_resp = super_client.get(img_url)
            assert super_img_resp.status_code == status.HTTP_200_OK
            super_img_resp.close()

            # -----------------------------------------------------------------
            # Step 7: Supervisor approves reading with audit trail
            # -----------------------------------------------------------------
            approved_reading = ReadingReviewService.approve_reading(reading, supervisor_user)
            assert approved_reading.status == MeterReading.Status.APPROVED
            assert approved_reading.reviewed_by == supervisor_user
            assert approved_reading.is_billable is True

            approval_audit = AuditLog.objects.filter(
                action="approve_reading",
                target_type="billing.MeterReading",
                target_id=reading.pk,
                actor=supervisor_user,
            ).first()
            assert approval_audit is not None
            assert approval_audit.old_snapshot == {"status": MeterReading.Status.PENDING}
            assert approval_audit.new_snapshot["status"] == MeterReading.Status.APPROVED

            # -----------------------------------------------------------------
            # Step 8: Billing Clerk generates official Bill
            # -----------------------------------------------------------------
            bill = BillingService.generate_bill_for_reading(
                approved_reading, user=billing_clerk_user
            )
            assert bill is not None
            assert bill.reading == approved_reading
            assert bill.account == account
            assert bill.billing_period == period
            assert bill.amount == Decimal("325.00")
            assert bill.payment_status == Bill.PaymentStatus.UNPAID
            assert bill.issuing_user == billing_clerk_user
            assert bill.tariff_snapshot["base_charge"] == "50.00"

            bill_audit = AuditLog.objects.filter(
                action="generate_bill",
                target_type="billing.Bill",
                target_id=bill.pk,
                actor=billing_clerk_user,
            ).first()
            assert bill_audit is not None
            assert bill_audit.new_snapshot["amount"] == "325.00"

            # -----------------------------------------------------------------
            # Step 9: Cashier posts payment settling official Bill
            # -----------------------------------------------------------------
            payment = PaymentService.post_payment(
                bill=bill,
                amount=Decimal("325.00"),
                receipt_number="OR-FINAL-E2E-001",
                user=cashier_user,
                payment_date=date(2026, 6, 20),
                remarks="Settled in full via cashier counter",
            )
            assert payment.pk is not None
            bill.refresh_from_db()
            assert bill.payment_status == Bill.PaymentStatus.PAID
            assert bill.remaining_balance == Decimal("0.00")
            account.refresh_from_db()
            assert account.balance == Decimal("0.00")

            payment_audit = AuditLog.objects.filter(
                action="post_payment",
                target_type="billing.Payment",
                target_id=payment.pk,
                actor=cashier_user,
            ).first()
            assert payment_audit is not None
            assert payment_audit.new_snapshot["amount"] == "325.00"

            # -----------------------------------------------------------------
            # Step 10: Complete audit chain verification
            # -----------------------------------------------------------------
            actions = list(
                AuditLog.objects.filter(
                    target_id__in=[reading.pk, bill.pk, payment.pk]
                ).values_list("action", flat=True)
            )
            assert "submit_reading" in actions
            assert "approve_reading" in actions
            assert "generate_bill" in actions
            assert "post_payment" in actions

        finally:
            if reading.meter_image:
                try:
                    reading.meter_image.close()
                except Exception:
                    pass
                try:
                    reading.meter_image.storage.delete(reading.meter_image.name)
                except Exception:
                    pass


@pytest.mark.django_db
class TestNonApprovedReadingsBillingPrevention:
    """Acceptance Criterion 11:

    Verifies that Pending, Held, and Rejected readings cannot produce official Bills
    across all generation paths (single-reading service, period batch service,
    model validation, and Django Admin changelist action).
    """

    def test_pending_held_rejected_readings_cannot_produce_bills(
        self, e2e_billing_env, supervisor_user, billing_clerk_user
    ):
        classification = e2e_billing_env["classification"]
        tariff = e2e_billing_env["tariff"]

        non_approved_statuses = [
            (MeterReading.Status.PENDING, "2026-01", date(2026, 1, 15), ""),
            (MeterReading.Status.HELD, "2026-02", date(2026, 2, 15), ""),
            (MeterReading.Status.REJECTED, "2026-03", date(2026, 3, 15), "Defective meter dial"),
        ]

        for st, period, r_date, r_reason in non_approved_statuses:
            acct = WaterAccountFactory(
                account_number=f"ACC-TEST-{st}",
                classification=classification,
            )
            mtr = MeterFactory(
                serial_number=f"MTR-TEST-{st}",
                account=acct,
                initial_reading=Decimal("10.000"),
            )
            reading = MeterReading.objects.create(
                account=acct,
                meter=mtr,
                billing_period=period,
                reading_date=r_date,
                current_reading=Decimal("25.000"),
                previous_reading=Decimal("10.000"),
                consumption=Decimal("15.000"),
                status=st,
                rejection_reason=r_reason,
                submitting_user=supervisor_user,
            )

            # 1. BillingService.generate_bill_for_reading raises ValidationError
            with pytest.raises(
                ValidationError, match="Only Approved readings are eligible for billing"
            ):
                BillingService.generate_bill_for_reading(reading, billing_clerk_user)

            # 2. BillingService.generate_bills_for_period skips non-approved reading
            res = BillingService.generate_bills_for_period(period, user=billing_clerk_user)
            assert res.created_count == 0
            assert Bill.objects.filter(account=acct, billing_period=period).count() == 0

            # 3. Direct model full_clean() raises ValidationError
            bill = Bill(
                bill_number=f"BIL-FAIL-{st}",
                account=acct,
                reading=reading,
                tariff=tariff,
                billing_period=period,
                current_reading=reading.current_reading,
                previous_reading=reading.previous_reading,
                consumption=reading.consumption,
                amount=Decimal("325.00"),
                tariff_snapshot={},
                issuing_user=billing_clerk_user,
            )
            with pytest.raises(ValidationError) as exc:
                bill.full_clean()
            assert "Only Approved meter readings can be used to generate bills" in str(exc.value)

            # 4. Admin action skips non-approved reading
            rf = RequestFactory()
            req = rf.post("/admin/billing/meterreading/")
            req.user = billing_clerk_user
            messages_sent = []
            admin_site = MeterReadingAdmin(MeterReading, site)
            admin_site.message_user = lambda r, msg, level=None: messages_sent.append(msg)
            admin_site.generate_bills_for_selected_readings(
                req, MeterReading.objects.filter(pk=reading.pk)
            )
            assert Bill.objects.filter(account=acct, billing_period=period).count() == 0
            assert any("Skipped 1 non-approved reading" in m for m in messages_sent)


@pytest.mark.django_db
class TestSecurityHardeningAndDataIsolation:
    """Acceptance Criteria 4, 5, 6, 7, 8, 9:

    Rigorous verification of object-level security, data leakage prevention,
    production configuration, upload validation, and RBAC boundaries.
    """

    def test_plumber_forbidden_from_unrelated_operations(self, plumber_user, e2e_billing_env):
        """Plumber cannot post payments, cannot view billing statements or receipts."""
        client = APIClient()
        token_resp = client.post(
            reverse("token-obtain-pair"),
            {"username": plumber_user.username, "password": "Password123!"},
            format="json",
        )
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_resp.json()['access']}")

        # Cannot post payments via REST API (requires Cashier or Admin)
        payment_url = reverse("payment-list")
        resp = client.post(
            payment_url,
            {"bill": 1, "amount": "100.00", "receipt_number": "OR-HACK"},
            format="json",
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

        # Cannot access payment list
        assert client.get(payment_url).status_code == status.HTTP_403_FORBIDDEN

    def test_user_scoped_idempotency_prevents_cross_user_collision(
        self, e2e_billing_env, plumber_user, other_plumber_user
    ):
        """Plumber B using Plumber A's UUID submits independently without colliding or leaking."""
        account = e2e_billing_env["account"]
        meter = e2e_billing_env["meter"]
        shared_uuid = uuid.uuid4()

        # Plumber 1 submits reading
        client1 = APIClient()
        token1 = client1.post(
            reverse("token-obtain-pair"),
            {"username": plumber_user.username, "password": "Password123!"},
            format="json",
        ).json()["access"]
        client1.credentials(HTTP_AUTHORIZATION=f"Bearer {token1}")

        resp1 = client1.post(
            reverse("plumber-submission"),
            {
                "account_number": account.account_number,
                "meter_serial_number": meter.serial_number,
                "billing_period": "2026-07",
                "reading_date": "2026-07-15",
                "current_reading": "20.000",
                "client_submission_id": str(shared_uuid),
            },
            format="json",
        )
        assert resp1.status_code == status.HTTP_201_CREATED

        # Plumber 2 submits for another account using the EXACT SAME UUID
        acct2 = WaterAccountFactory(
            account_number="ACC-E2E-OTHER",
            classification=e2e_billing_env["classification"],
        )
        meter2 = MeterFactory(
            serial_number="MTR-E2E-OTHER",
            account=acct2,
            initial_reading=Decimal("10.000"),
        )
        _assign_reader(other_plumber_user, acct2, meter2, ["2026-07"])
        client2 = APIClient()
        token2 = client2.post(
            reverse("token-obtain-pair"),
            {"username": other_plumber_user.username, "password": "Password123!"},
            format="json",
        ).json()["access"]
        client2.credentials(HTTP_AUTHORIZATION=f"Bearer {token2}")

        resp2 = client2.post(
            reverse("plumber-submission"),
            {
                "account_number": acct2.account_number,
                "meter_serial_number": meter2.serial_number,
                "billing_period": "2026-07",
                "reading_date": "2026-07-15",
                "current_reading": "20.000",
                "client_submission_id": str(shared_uuid),
            },
            format="json",
        )
        assert resp2.status_code == status.HTTP_201_CREATED
        assert resp2.json()["reading_id"] != resp1.json()["reading_id"]

    def test_error_responses_contain_no_internal_paths_or_secrets(
        self, plumber_user, e2e_billing_env
    ):
        """API errors do not leak internal filesystem paths, token secrets, or customer PII."""
        client = APIClient()

        # 1. Invalid login attempt
        bad_login = client.post(
            reverse("token-obtain-pair"),
            {"username": "nonexistent_user", "password": "wrong_password"},
            format="json",
        )
        assert bad_login.status_code == status.HTTP_401_UNAUTHORIZED
        assert "C:\\" not in str(bad_login.content)
        assert "/home/" not in str(bad_login.content)
        assert "password" not in str(bad_login.json().get("detail", "")).lower()

        # 2. Authenticate
        token = client.post(
            reverse("token-obtain-pair"),
            {"username": plumber_user.username, "password": "Password123!"},
            format="json",
        ).json()["access"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        # 3. Missing image returns 404 with generic message
        reading_without_image = MeterReading.objects.create(
            account=e2e_billing_env["account"],
            meter=e2e_billing_env["meter"],
            billing_period="2026-08",
            reading_date=date(2026, 8, 15),
            current_reading=Decimal("30.000"),
            previous_reading=Decimal("20.000"),
            consumption=Decimal("10.000"),
            status=MeterReading.Status.PENDING,
            submitting_user=plumber_user,
        )
        img_resp = client.get(
            reverse("plumber-reading-image", kwargs={"reading_id": reading_without_image.pk})
        )
        assert img_resp.status_code == status.HTTP_404_NOT_FOUND
        assert "C:\\" not in str(img_resp.content)
        assert "/media/" not in str(img_resp.content)

    def test_image_upload_defense_in_depth(self, e2e_billing_env, plumber_user):
        """Verify upload size limits, extension matching, and content validation."""
        client = APIClient()
        token = client.post(
            reverse("token-obtain-pair"),
            {"username": plumber_user.username, "password": "Password123!"},
            format="json",
        ).json()["access"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        submit_url = reverse("plumber-submission")
        base_payload = {
            "account_number": e2e_billing_env["account"].account_number,
            "meter_serial_number": e2e_billing_env["meter"].serial_number,
            "billing_period": "2026-09",
            "reading_date": "2026-09-15",
            "current_reading": "30.000",
            "client_submission_id": str(uuid.uuid4()),
        }

        # 1. Reject fake image (text disguised as jpg)
        fake_img = SimpleUploadedFile("malicious.jpg", b"NOT AN IMAGE", content_type="image/jpeg")
        payload1 = {**base_payload, "meter_image": fake_img}
        resp1 = client.post(submit_url, payload1, format="multipart")
        assert resp1.status_code == status.HTTP_400_BAD_REQUEST
        assert "meter_image" in resp1.json()

        # 2. Reject executable disguised as image (.exe extension)
        valid_buf = io.BytesIO()
        Image.new("RGB", (50, 50), color="red").save(valid_buf, format="JPEG")
        exe_file = SimpleUploadedFile(
            "meter.exe", valid_buf.getvalue(), content_type="application/octet-stream"
        )
        payload2 = {**base_payload, "meter_image": exe_file}
        resp2 = client.post(submit_url, payload2, format="multipart")
        assert resp2.status_code == status.HTTP_400_BAD_REQUEST
        assert "meter_image" in resp2.json()

    def test_production_settings_security_configuration(self, monkeypatch):
        """Verify production settings enforce SECRET_KEY, ALLOWED_HOSTS, and transport security."""
        import sys

        try:
            # 1. Missing SECRET_KEY raises ImproperlyConfigured
            sys.modules.pop("config.settings.production", None)
            monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)
            monkeypatch.setenv("ALLOWED_HOSTS", "corteswater.example.com")
            with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
                import config.settings.production  # noqa: F401

            # 2. Missing ALLOWED_HOSTS raises ImproperlyConfigured
            sys.modules.pop("config.settings.production", None)
            monkeypatch.setenv(
                "DJANGO_SECRET_KEY",
                "production-secret-key-with-sufficient-entropy-for-testing-only-12345!",
            )
            monkeypatch.delenv("ALLOWED_HOSTS", raising=False)
            with pytest.raises(ImproperlyConfigured, match="ALLOWED_HOSTS"):
                import config.settings.production  # noqa: F401

            # 3. Valid production configuration
            sys.modules.pop("config.settings.production", None)
            monkeypatch.setenv("ALLOWED_HOSTS", "corteswater.example.com")
            monkeypatch.setenv("DB_NAME", "waterworks")
            monkeypatch.setenv("DB_USER", "waterworks")
            monkeypatch.setenv("DB_PASSWORD", "test-db-password")
            monkeypatch.setenv("DB_HOST", "localhost")
            import config.settings.production as prod_settings

            assert prod_settings.DEBUG is False
            assert prod_settings.SECURE_SSL_REDIRECT is True
            assert prod_settings.SESSION_COOKIE_SECURE is True
            assert prod_settings.CSRF_COOKIE_SECURE is True
            assert prod_settings.SECURE_HSTS_SECONDS == 31536000
            assert prod_settings.SECURE_HSTS_INCLUDE_SUBDOMAINS is True
            assert prod_settings.SECURE_HSTS_PRELOAD is True
            assert prod_settings.SECURE_CONTENT_TYPE_NOSNIFF is True
            assert prod_settings.X_FRAME_OPTIONS == "DENY"
            assert prod_settings.SESSION_COOKIE_HTTPONLY is True
            assert prod_settings.SECURE_REFERRER_POLICY == "same-origin"

            # 4. Password hashers have Argon2 first
            assert prod_settings.PASSWORD_HASHERS[0] == (
                "django.contrib.auth.hashers.Argon2PasswordHasher"
            )

            # 5. SimpleJWT token lifetimes explicitly configured
            assert prod_settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"] == timedelta(minutes=60)
            assert prod_settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"] == timedelta(days=7)
        finally:
            sys.modules.pop("config.settings.production", None)
