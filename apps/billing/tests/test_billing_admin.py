from datetime import date

import pytest
from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory
from django.urls import reverse

from apps.billing.admin import BillAdmin, MeterReadingAdmin, TariffAdmin
from apps.billing.models import Bill, MeterReading, Tariff
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    AdministratorUserFactory,
    BillFactory,
    BillingClerkUserFactory,
    MeterFactory,
    MeterReadingFactory,
    SupervisorUserFactory,
    TariffBracketFactory,
    TariffFactory,
    WaterAccountFactory,
)


class DummySite(AdminSite):
    pass


@pytest.mark.django_db
class TestTariffAdminPermissions:
    def test_admin_permissions(self):
        site = DummySite()
        admin = TariffAdmin(Tariff, site)
        rf = RequestFactory()

        admin_user = AdministratorUserFactory()
        clerk = BillingClerkUserFactory()
        supervisor = SupervisorUserFactory()

        req_admin = rf.get("/")
        req_admin.user = admin_user
        assert admin.has_view_permission(req_admin) is True
        assert admin.has_add_permission(req_admin) is True
        assert admin.has_change_permission(req_admin) is True
        assert admin.has_delete_permission(req_admin) is False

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


@pytest.mark.django_db
class TestBillAdminPermissions:
    def test_bill_admin_permissions(self):
        site = DummySite()
        admin = BillAdmin(Bill, site)
        rf = RequestFactory()

        admin_user = AdministratorUserFactory()
        clerk = BillingClerkUserFactory()
        supervisor = SupervisorUserFactory()

        assert "payment_status" in admin.readonly_fields
        assert "due_date" in admin.readonly_fields

        for user in (admin_user, clerk, supervisor):
            req = rf.get("/")
            req.user = user
            assert admin.has_view_permission(req) is True
            assert admin.has_add_permission(req) is False
            assert admin.has_change_permission(req) is False
            assert admin.has_delete_permission(req) is False

    def test_bill_admin_blocks_direct_add_and_payment_status_edit(self, client):
        bill = BillFactory(payment_status=Bill.PaymentStatus.UNPAID)
        add_url = reverse("admin:billing_bill_add")
        change_url = reverse("admin:billing_bill_change", args=[bill.pk])

        for user in (BillingClerkUserFactory(), AdministratorUserFactory()):
            client.force_login(user)
            assert client.get(add_url).status_code == 403
            assert (
                client.post(change_url, {"payment_status": Bill.PaymentStatus.PAID}).status_code
                == 403
            )
            bill.refresh_from_db()
            assert bill.payment_status == Bill.PaymentStatus.UNPAID

    def test_statement_link_in_list_display(self):
        site = DummySite()
        admin = BillAdmin(Bill, site)
        bill = BillFactory()
        link = admin.statement_link(bill)
        expected_url = reverse("bill-statement", kwargs={"pk": bill.pk})
        assert expected_url in link
        assert "Print Statement" in link


@pytest.mark.django_db
class TestBillAdminGenerateView:
    @pytest.fixture
    def setup_data(self):
        classification = AccountClassificationFactory(name="Residential")
        account = WaterAccountFactory(classification=classification)
        meter = MeterFactory(account=account)
        tariff = TariffFactory(classification=classification, effective_date=date(2026, 1, 1))
        TariffBracketFactory(tariff=tariff)
        reading = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            status=MeterReading.Status.APPROVED,
        )
        return {"account": account, "reading": reading, "tariff": tariff}

    def test_generate_view_post_by_billing_clerk(self, setup_data, client):
        clerk = BillingClerkUserFactory()
        client.force_login(clerk)

        url = reverse("admin:billing_bill_generate")
        response = client.post(url, {"billing_period": "2026-01"}, follow=True)
        assert response.status_code == 200
        assert Bill.objects.filter(billing_period="2026-01").count() == 1

    def test_generate_view_forbidden_for_supervisor(self, client):
        supervisor = SupervisorUserFactory()
        client.force_login(supervisor)

        url = reverse("admin:billing_bill_generate")
        response = client.post(url, {"billing_period": "2026-01"})
        assert response.status_code == 403


@pytest.mark.django_db
class TestMeterReadingAdminGenerateBillsAction:
    @pytest.fixture
    def setup_readings(self):
        classification = AccountClassificationFactory()
        tariff = TariffFactory(classification=classification, effective_date=date(2026, 1, 1))
        TariffBracketFactory(tariff=tariff)

        acc1 = WaterAccountFactory(classification=classification)
        acc2 = WaterAccountFactory(classification=classification)

        r1 = MeterReadingFactory(
            account=acc1,
            meter=MeterFactory(account=acc1),
            billing_period="2026-01",
            status=MeterReading.Status.APPROVED,
        )
        r2 = MeterReadingFactory(
            account=acc2,
            meter=MeterFactory(account=acc2),
            billing_period="2026-01",
            status=MeterReading.Status.PENDING,
        )
        return {"r1": r1, "r2": r2}

    def test_action_generates_for_approved_and_skips_pending(self, setup_readings):
        site = DummySite()
        admin = MeterReadingAdmin(MeterReading, site)
        rf = RequestFactory()

        clerk = BillingClerkUserFactory()
        req = rf.post("/")
        req.user = clerk
        # Attach message framework
        from django.contrib.messages.storage.fallback import FallbackStorage

        setattr(req, "session", {})
        setattr(req, "_messages", FallbackStorage(req))

        qs = MeterReading.objects.filter(pk__in=[setup_readings["r1"].pk, setup_readings["r2"].pk])
        admin.generate_bills_for_selected_readings(req, qs)

        # Only approved reading was billed
        assert Bill.objects.count() == 1
        assert Bill.objects.filter(account=setup_readings["r1"].account).exists()
        assert not Bill.objects.filter(account=setup_readings["r2"].account).exists()

    def test_action_denied_for_unauthorized_user(self, setup_readings):
        site = DummySite()
        admin = MeterReadingAdmin(MeterReading, site)
        rf = RequestFactory()

        supervisor = SupervisorUserFactory()
        req = rf.post("/")
        req.user = supervisor
        from django.contrib.messages.storage.fallback import FallbackStorage

        setattr(req, "session", {})
        setattr(req, "_messages", FallbackStorage(req))

        qs = MeterReading.objects.filter(pk=setup_readings["r1"].pk)
        admin.generate_bills_for_selected_readings(req, qs)

        assert Bill.objects.count() == 0
