from decimal import Decimal

import pytest
from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory
from django.urls import reverse

from apps.billing.admin import BillAdmin, PaymentAdmin, WaterAccountAdmin
from apps.billing.forms import PostPaymentForm
from apps.billing.models import Bill, Payment, WaterAccount
from apps.billing.tests.factories import (
    AdministratorUserFactory,
    BillFactory,
    BillingClerkUserFactory,
    CashierUserFactory,
    PaymentFactory,
    PlumberUserFactory,
    SupervisorUserFactory,
    UserFactory,
    WaterAccountFactory,
)


class DummySite(AdminSite):
    pass


@pytest.mark.django_db
class TestPaymentAdminPermissions:
    def test_payment_admin_role_permissions(self):
        site = DummySite()
        admin = PaymentAdmin(Payment, site)
        rf = RequestFactory()

        admin_user = AdministratorUserFactory()
        cashier = CashierUserFactory()
        clerk = BillingClerkUserFactory()
        supervisor = SupervisorUserFactory()
        regular_staff = UserFactory(is_staff=True)

        req_admin = rf.get("/")
        req_admin.user = admin_user
        assert admin.has_view_permission(req_admin) is True
        assert admin.has_add_permission(req_admin) is True
        assert admin.has_change_permission(req_admin) is False
        assert admin.has_delete_permission(req_admin) is False

        req_cashier = rf.get("/")
        req_cashier.user = cashier
        assert admin.has_view_permission(req_cashier) is True
        assert admin.has_add_permission(req_cashier) is True
        assert admin.has_change_permission(req_cashier) is False
        assert admin.has_delete_permission(req_cashier) is False

        req_clerk = rf.get("/")
        req_clerk.user = clerk
        assert admin.has_view_permission(req_clerk) is True
        assert admin.has_add_permission(req_clerk) is False
        assert admin.has_change_permission(req_clerk) is False
        assert admin.has_delete_permission(req_clerk) is False

        req_supervisor = rf.get("/")
        req_supervisor.user = supervisor
        assert admin.has_view_permission(req_supervisor) is True
        assert admin.has_add_permission(req_supervisor) is False
        assert admin.has_delete_permission(req_supervisor) is False

        req_staff = rf.get("/")
        req_staff.user = regular_staff
        assert admin.has_view_permission(req_staff) is False
        assert admin.has_add_permission(req_staff) is False
        assert admin.has_delete_permission(req_staff) is False

        req_plumber = rf.get("/")
        req_plumber.user = PlumberUserFactory(is_staff=True)
        assert admin.has_view_permission(req_plumber) is False

        req_inactive = rf.get("/")
        req_inactive.user = CashierUserFactory(is_active=False)
        assert admin.has_view_permission(req_inactive) is False

    def test_post_payment_form_is_transport_only(self):
        bill = BillFactory(amount=Decimal("100.00"), payment_status=Bill.PaymentStatus.UNPAID)
        PaymentFactory(bill=bill, amount=Decimal("50.00"), receipt_number="OR-FORM-EXIST")
        form = PostPaymentForm(
            data={
                "bill": bill.pk,
                "amount": "999.00",
                "receipt_number": "OR-FORM-EXIST",
                "payment_date": "2026-02-15",
            }
        )
        assert form.is_valid(), form.errors

    def test_bill_admin_deletion_denied_for_all_roles(self):
        site = DummySite()
        admin = BillAdmin(Bill, site)
        rf = RequestFactory()

        for user in [
            CashierUserFactory(),
            BillingClerkUserFactory(),
            SupervisorUserFactory(),
            UserFactory(is_staff=True),
        ]:
            req = rf.get("/")
            req.user = user
            assert admin.has_delete_permission(req) is False


@pytest.mark.django_db
class TestPaymentAdminViews:
    def test_post_payment_view_accessible_by_cashier(self, client):
        cashier = CashierUserFactory()
        client.force_login(cashier)

        url = reverse("admin:billing_payment_post")
        response = client.get(url)
        assert response.status_code == 200
        assert "Post Water Bill Payment" in response.content.decode()

    def test_post_payment_view_forbidden_for_clerk_and_supervisor(self, client):
        clerk = BillingClerkUserFactory()
        client.force_login(clerk)

        url = reverse("admin:billing_payment_post")
        response = client.get(url)
        assert response.status_code == 403

        supervisor = SupervisorUserFactory()
        client.force_login(supervisor)
        response = client.get(url)
        assert response.status_code == 403

    def test_account_search_in_post_payment_view(self, client):
        cashier = CashierUserFactory()
        client.force_login(cashier)

        account = WaterAccountFactory(account_number="ACC-POST-TEST")
        bill1 = BillFactory(account=account, amount=Decimal("450.00"), billing_period="2026-01")

        url = reverse("admin:billing_payment_post")
        response = client.get(f"{url}?account_search=ACC-POST-TEST")
        assert response.status_code == 200
        content = response.content.decode()
        assert "ACC-POST-TEST" in content
        assert bill1.bill_number in content
        assert "₱450.00" in content

    def test_post_payment_submission(self, client):
        cashier = CashierUserFactory()
        client.force_login(cashier)

        account = WaterAccountFactory()
        bill = BillFactory(
            account=account, amount=Decimal("300.00"), payment_status=Bill.PaymentStatus.UNPAID
        )

        url = reverse("admin:billing_payment_post")
        post_data = {
            "bill": bill.pk,
            "amount": "150.00",
            "receipt_number": "OR-ADM-POST-01",
            "payment_date": "2026-02-15",
            "remarks": "Over the counter",
        }
        response = client.post(url, post_data, follow=True)
        assert response.status_code == 200
        assert Payment.objects.filter(receipt_number="OR-ADM-POST-01").exists()

        bill.refresh_from_db()
        assert bill.payment_status == Bill.PaymentStatus.PARTIALLY_PAID
        assert bill.balance == Decimal("150.00")

    def test_add_payment_redirects_to_post(self, client):
        cashier = CashierUserFactory()
        client.force_login(cashier)

        url = reverse("admin:billing_payment_add")
        response = client.get(url)
        assert response.status_code == 302
        assert reverse("admin:billing_payment_post") in response.url


@pytest.mark.django_db
class TestAdminDisplayLinks:
    def test_bill_admin_displays(self):
        site = DummySite()
        admin = BillAdmin(Bill, site)
        bill = BillFactory(amount=Decimal("500.00"), payment_status=Bill.PaymentStatus.UNPAID)

        assert admin.total_paid_display(bill) == "₱0.00"
        assert admin.balance_display(bill) == "₱500.00"
        link = admin.post_payment_link(bill)
        assert "Post Payment" in link
        assert str(bill.pk) in link

        # Mark paid
        bill.payment_status = Bill.PaymentStatus.PAID
        bill.save(update_fields=["payment_status"])
        assert "Paid" in admin.post_payment_link(bill)

    def test_water_account_admin_displays(self):
        site = DummySite()
        admin = WaterAccountAdmin(WaterAccount, site)
        account = WaterAccountFactory()
        BillFactory(account=account, amount=Decimal("300.00"))

        assert admin.balance_display(account) == "₱300.00"
        unpaid_link = admin.unpaid_bills_link(account)
        assert "1 Unpaid (Pay)" in unpaid_link

    def test_payment_admin_displays(self):
        site = DummySite()
        admin = PaymentAdmin(Payment, site)
        payment = PaymentFactory(amount=Decimal("125.50"))

        assert admin.amount_display(payment) == "₱125.50"
        assert admin.account_display(payment) == payment.bill.account.account_number
        assert admin.customer_display(payment) == payment.bill.account.customer.full_name
        assert payment.bill.bill_number in admin.bill_link(payment)
