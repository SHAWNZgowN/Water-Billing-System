from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, User
from django.urls import reverse

from apps.billing.models import (
    AccountClassification,
    AuditLog,
    Bill,
    Customer,
    Meter,
    MeterReading,
    Payment,
    ReadingImportBatch,
    ReadingImportRow,
    Tariff,
    TariffBracket,
    WaterAccount,
)
from apps.billing.permissions import (
    RoleBasedAdminMixin,
    is_admin,
    is_billing_clerk_or_admin,
    is_cashier_or_admin,
    is_office_staff,
    is_plumber,
    is_supervisor_or_admin,
)


@pytest.mark.django_db
class TestRoleBoundaries:
    """Test suite proving strict boundaries for staff roles.

    Enforces Administrator, Supervisor, Billing Clerk, and Cashier permissions.
    """

    @pytest.fixture(autouse=True)
    def setup_roles_and_test_data(self):
        admin_group, _ = Group.objects.get_or_create(name="Administrator")
        sup_group, _ = Group.objects.get_or_create(name="Supervisor")
        clerk_group, _ = Group.objects.get_or_create(name="Billing Clerk")
        cashier_group, _ = Group.objects.get_or_create(name="Cashier")

        self.admin = User.objects.create_user(
            username="role_admin", password="password123", is_staff=True
        )
        self.admin.groups.add(admin_group)

        self.supervisor = User.objects.create_user(
            username="role_supervisor", password="password123", is_staff=True
        )
        self.supervisor.groups.add(sup_group)

        self.clerk = User.objects.create_user(
            username="role_clerk", password="password123", is_staff=True
        )
        self.clerk.groups.add(clerk_group)

        self.cashier = User.objects.create_user(
            username="role_cashier", password="password123", is_staff=True
        )
        self.cashier.groups.add(cashier_group)

        plumber_group, _ = Group.objects.get_or_create(name="Plumber")
        self.plumber = User.objects.create_user(
            username="role_plumber", password="password123", is_staff=False
        )
        self.plumber.groups.add(plumber_group)

        self.classification = AccountClassification.objects.create(name="Residential")
        self.tariff = Tariff.objects.create(
            classification=self.classification,
            name="[SAMPLE DATA] Role Test Tariff",
            base_charge=Decimal("50.00"),
            effective_date=date(2026, 1, 1),
        )
        TariffBracket.objects.create(
            tariff=self.tariff,
            tier_order=1,
            lower_bound=Decimal("0.000"),
            upper_bound=Decimal("10.000"),
            rate=Decimal("15.00"),
        )
        TariffBracket.objects.create(
            tariff=self.tariff,
            tier_order=2,
            lower_bound=Decimal("10.000"),
            upper_bound=None,
            rate=Decimal("25.00"),
        )

        self.customer = Customer.objects.create(first_name="Test", last_name="Customer")
        self.account = WaterAccount.objects.create(
            account_number="ACC-ROLE-001",
            customer=self.customer,
            classification=self.classification,
            address="Poblacion",
            barangay="Poblacion",
            status=WaterAccount.Status.ACTIVE,
        )
        self.meter = Meter.objects.create(
            serial_number="MTR-ROLE-001",
            account=self.account,
            size="1/2 inch",
            installation_date=date(2026, 1, 1),
            initial_reading=Decimal("10.000"),
            is_active=True,
        )
        self.reading = MeterReading.objects.create(
            account=self.account,
            meter=self.meter,
            billing_period="2026-09",
            reading_date=date(2026, 9, 18),
            current_reading=Decimal("25.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("15.000"),
            status=MeterReading.Status.APPROVED,
            submitting_user=self.admin,
        )
        self.batch = ReadingImportBatch.objects.create(
            original_filename="role_test.csv",
            uploader=self.admin,
            status=ReadingImportBatch.Status.PREVIEWED,
            total_rows=1,
            valid_rows_count=1,
            error_rows_count=0,
        )
        ReadingImportRow.objects.create(
            batch=self.batch,
            row_number=1,
            account_number=self.account.account_number,
            meter_serial_number=self.meter.serial_number,
            billing_period="2026-10",
            reading_date=date(2026, 10, 18),
            current_reading=Decimal("35.000"),
            status=ReadingImportRow.Status.VALID,
        )

    # =========================================================================
    # 1. Permission Helper Matrix Checks
    # =========================================================================
    def test_permission_predicates(self):
        """Verify role predicate evaluation."""
        assert is_admin(self.admin) is True
        assert is_admin(self.supervisor) is False
        assert is_admin(self.clerk) is False
        assert is_admin(self.cashier) is False

        assert is_supervisor_or_admin(self.admin) is True
        assert is_supervisor_or_admin(self.supervisor) is True
        assert is_supervisor_or_admin(self.clerk) is False
        assert is_supervisor_or_admin(self.cashier) is False

        assert is_billing_clerk_or_admin(self.admin) is True
        assert is_billing_clerk_or_admin(self.supervisor) is False
        assert is_billing_clerk_or_admin(self.clerk) is True
        assert is_billing_clerk_or_admin(self.cashier) is False

        assert is_cashier_or_admin(self.admin) is True
        assert is_cashier_or_admin(self.supervisor) is False
        assert is_cashier_or_admin(self.clerk) is False
        assert is_cashier_or_admin(self.cashier) is True

        assert is_office_staff(self.admin) is True
        assert is_office_staff(self.supervisor) is True
        assert is_office_staff(self.clerk) is True
        assert is_office_staff(self.cashier) is True
        assert is_office_staff(self.plumber) is False

    def test_role_helpers_reject_inactive_users_and_no_deceptive_mixin_aliases(self):
        for helper in (
            is_admin,
            is_supervisor_or_admin,
            is_billing_clerk_or_admin,
            is_cashier_or_admin,
            is_office_staff,
        ):
            self.admin.is_active = False
            assert helper(self.admin) is False
            self.admin.is_active = True

        self.plumber.is_active = False
        assert is_plumber(self.plumber) is False
        self.plumber.is_active = True

        for alias in (
            "_is_admin",
            "_is_supervisor_or_admin",
            "_is_billing_clerk_or_admin",
            "_is_cashier_or_admin",
        ):
            assert not hasattr(RoleBasedAdminMixin, alias)

    # =========================================================================
    # 2. Administrator Role Boundaries
    # =========================================================================
    def test_administrator_capabilities(self, client):
        """Administrator can access master data, imports, billing, and payments."""
        client.force_login(self.admin)

        # Master data access
        assert client.get(reverse("admin:billing_wateraccount_add")).status_code == 200
        assert client.get(reverse("admin:billing_tariff_add")).status_code == 200
        assert client.get(reverse("admin:billing_meter_add")).status_code == 200
        assert client.get(reverse("admin:billing_customer_add")).status_code == 200

        # Import, billing, and payment screens
        assert client.get(reverse("admin:billing_readingimportbatch_add")).status_code == 200
        assert client.get(reverse("admin:billing_bill_generate")).status_code == 200
        assert client.get(reverse("admin:billing_payment_post")).status_code == 200

    def test_administrator_cannot_delete_payments_or_audit_logs(self, client):
        """Even administrator cannot hard-delete payments or audit logs."""
        bill = Bill.objects.create(
            bill_number="BIL-ROLE-ADMIN",
            account=self.account,
            reading=self.reading,
            tariff=self.tariff,
            billing_period="2026-09",
            current_reading=Decimal("25.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("15.000"),
            amount=Decimal("325.00"),
            tariff_snapshot={"base_charge": "50.00"},
            issuing_user=self.admin,
        )
        payment = Payment.objects.create(
            bill=bill,
            amount=Decimal("100.00"),
            receipt_number="OR-ROLE-ADMIN",
            posting_user=self.admin,
        )
        audit_log = AuditLog.objects.create(
            actor=self.admin,
            action="test_action",
            target_type="billing.Payment",
            target_id=payment.pk,
            reason="Test",
        )

        client.force_login(self.admin)
        del_pay_resp = client.post(f"/admin/billing/payment/{payment.pk}/delete/", {"post": "yes"})
        assert del_pay_resp.status_code == 403

        del_audit_resp = client.post(
            f"/admin/billing/auditlog/{audit_log.pk}/delete/", {"post": "yes"}
        )
        assert del_audit_resp.status_code == 403

    # =========================================================================
    # 3. Supervisor Role Boundaries
    # =========================================================================
    def test_supervisor_capabilities(self, client):
        """Supervisor can upload and confirm batches and review readings."""
        client.force_login(self.supervisor)

        # Can access reading import upload
        assert client.get(reverse("admin:billing_readingimportbatch_add")).status_code == 200

        # Can access batch confirm
        confirm_url = reverse("admin:billing_readingimportbatch_confirm", args=[self.batch.pk])
        assert client.get(confirm_url).status_code == 200

        # Can approve and hold readings via admin action
        pending_reading = MeterReading.objects.create(
            account=self.account,
            meter=self.meter,
            billing_period="2026-11",
            reading_date=date(2026, 11, 18),
            current_reading=Decimal("45.000"),
            previous_reading=Decimal("25.000"),
            consumption=Decimal("20.000"),
            status=MeterReading.Status.PENDING,
            submitting_user=self.supervisor,
        )
        resp = client.post(
            reverse("admin:billing_meterreading_changelist"),
            {
                "action": "approve_selected_readings",
                "_selected_action": [pending_reading.pk],
            },
            follow=True,
        )
        assert resp.status_code == 200
        pending_reading.refresh_from_db()
        assert pending_reading.status == MeterReading.Status.APPROVED

    def test_supervisor_restrictions(self, client):
        """Supervisor cannot edit master data, generate bills, or post payments."""
        client.force_login(self.supervisor)

        # Cannot add master data (403)
        assert client.get(reverse("admin:billing_wateraccount_add")).status_code == 403
        assert client.get(reverse("admin:billing_tariff_add")).status_code == 403
        assert client.get(reverse("admin:billing_customer_add")).status_code == 403
        assert client.get(reverse("admin:billing_meter_add")).status_code == 403

        # Cannot generate bills (403)
        assert client.get(reverse("admin:billing_bill_generate")).status_code == 403
        assert client.post(reverse("admin:billing_bill_generate"), {}).status_code == 403

        # Cannot post payments (403)
        assert client.get(reverse("admin:billing_payment_post")).status_code == 403
        assert client.post(reverse("admin:billing_payment_post"), {}).status_code == 403

    # =========================================================================
    # 4. Billing Clerk Role Boundaries
    # =========================================================================
    def test_billing_clerk_capabilities(self, client):
        """Billing Clerk can access the bill generation screen."""
        client.force_login(self.clerk)
        assert client.get(reverse("admin:billing_bill_generate")).status_code == 200

    def test_billing_clerk_restrictions(self, client):
        """Billing Clerk cannot upload imports, confirm batches, or post payments."""
        client.force_login(self.clerk)

        # Cannot access reading import upload or confirm (403)
        assert client.get(reverse("admin:billing_readingimportbatch_add")).status_code == 403
        confirm_url = reverse("admin:billing_readingimportbatch_confirm", args=[self.batch.pk])
        assert client.get(confirm_url).status_code == 403
        assert client.post(confirm_url).status_code == 403

        # Cannot post payments (403)
        assert client.get(reverse("admin:billing_payment_post")).status_code == 403
        assert client.post(reverse("admin:billing_payment_post"), {}).status_code == 403

        # Cannot add master data (403)
        assert client.get(reverse("admin:billing_wateraccount_add")).status_code == 403
        assert client.get(reverse("admin:billing_tariff_add")).status_code == 403

    # =========================================================================
    # 5. Cashier Role Boundaries
    # =========================================================================
    def test_cashier_capabilities(self, client):
        """Cashier can access payment posting screen."""
        client.force_login(self.cashier)
        assert client.get(reverse("admin:billing_payment_post")).status_code == 200

    def test_cashier_restrictions(self, client):
        """Cashier cannot generate bills, upload imports, confirm batches, or edit master data."""
        client.force_login(self.cashier)

        # Cannot generate bills (403)
        assert client.get(reverse("admin:billing_bill_generate")).status_code == 403
        assert client.post(reverse("admin:billing_bill_generate"), {}).status_code == 403

        # Cannot upload or confirm reading imports (403)
        assert client.get(reverse("admin:billing_readingimportbatch_add")).status_code == 403
        confirm_url = reverse("admin:billing_readingimportbatch_confirm", args=[self.batch.pk])
        assert client.get(confirm_url).status_code == 403
        assert client.post(confirm_url).status_code == 403

        # Cannot add master data (403)
        assert client.get(reverse("admin:billing_wateraccount_add")).status_code == 403
        assert client.get(reverse("admin:billing_tariff_add")).status_code == 403

    def test_cashier_cannot_change_posted_payment(self, client):
        """Cashier cannot edit a posted payment (has_change_permission=False)."""
        bill = Bill.objects.create(
            bill_number="BIL-ROLE-CASHIER",
            account=self.account,
            reading=self.reading,
            tariff=self.tariff,
            billing_period="2026-09",
            current_reading=Decimal("25.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("15.000"),
            amount=Decimal("325.00"),
            tariff_snapshot={"base_charge": "50.00"},
            issuing_user=self.admin,
        )
        payment = Payment.objects.create(
            bill=bill,
            amount=Decimal("100.00"),
            receipt_number="OR-ROLE-CASHIER",
            posting_user=self.cashier,
        )

        client.force_login(self.cashier)
        change_url = reverse("admin:billing_payment_change", args=[payment.pk])
        # Posting changes to an existing payment is blocked
        resp = client.post(change_url, {"amount": "150.00"})
        assert resp.status_code == 403

    # 6. Plumber Role Boundaries
    def test_plumber_denied_admin_access(self, client):
        """Plumber cannot access Django admin (redirects to login)."""
        client.force_login(self.plumber)
        response = client.get("/admin/")
        assert response.status_code in [302, 403]

    def test_plumber_cannot_access_staff_views(self, client):
        """Plumber cannot access billing statements or payment receipts."""
        client.force_login(self.plumber)
        assert client.get(reverse("bill-statement", args=[1])).status_code == 403
        assert client.get(reverse("payment-receipt", args=[1])).status_code == 403

    def test_plumber_jwt_access_boundary(self, api_client):
        """Plumber can access plumber submission endpoints via JWT; non-plumbers are rejected."""
        # 1. Plumber obtains token and accesses plumber submission
        token_resp = api_client.post(
            "/api/v1/token/",
            {"username": "role_plumber", "password": "password123"},
            format="json",
        )
        assert token_resp.status_code == 200
        plumber_token = token_resp.json()["access"]

        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {plumber_token}")
        assert api_client.post("/api/v1/plumber/submission/").status_code in [200, 201, 400]

        # 2. Clerk obtains token and is rejected from plumber submission
        clerk_token_resp = api_client.post(
            "/api/v1/token/",
            {"username": "role_clerk", "password": "password123"},
            format="json",
        )
        assert clerk_token_resp.status_code == 200
        clerk_token = clerk_token_resp.json()["access"]

        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {clerk_token}")
        assert api_client.post("/api/v1/plumber/submission/").status_code == 403
