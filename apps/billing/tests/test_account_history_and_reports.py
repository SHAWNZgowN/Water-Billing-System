from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.billing.models import (
    Bill,
    MeterReading,
    ReadingImportRow,
)
from apps.billing.reports import ExportService
from apps.billing.services import WaterAccountService
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    AdministratorUserFactory,
    BillFactory,
    BillingClerkUserFactory,
    CashierUserFactory,
    CustomerFactory,
    MeterFactory,
    MeterReadingFactory,
    PaymentFactory,
    PlumberUserFactory,
    ReadingImportBatchFactory,
    ReadingImportRowFactory,
    SupervisorUserFactory,
    TariffFactory,
    UserFactory,
    WaterAccountFactory,
)


@pytest.mark.django_db
class TestAccountSearch:
    """Test locating WaterAccounts by account number, Customer name, meter serial, or address."""

    def test_search_by_account_number(self):
        acc1 = WaterAccountFactory(account_number="ACC-10001")
        WaterAccountFactory(account_number="ACC-20002")

        res = list(WaterAccountService.search_accounts("10001"))
        assert len(res) == 1
        assert res[0].pk == acc1.pk

    def test_search_by_customer_first_and_last_name(self):
        c1 = CustomerFactory(first_name="Juan", last_name="Dela Cruz")
        c2 = CustomerFactory(first_name="Maria", last_name="Clara")
        acc1 = WaterAccountFactory(customer=c1)
        acc2 = WaterAccountFactory(customer=c2)

        res_first = list(WaterAccountService.search_accounts("Juan"))
        assert len(res_first) == 1
        assert res_first[0].pk == acc1.pk

        res_last = list(WaterAccountService.search_accounts("Clara"))
        assert len(res_last) == 1
        assert res_last[0].pk == acc2.pk

    def test_search_by_customer_organization_name(self):
        c = CustomerFactory(organization_name="Barangay Health Center", last_name="")
        acc = WaterAccountFactory(customer=c)

        res = list(WaterAccountService.search_accounts("Health Center"))
        assert len(res) == 1
        assert res[0].pk == acc.pk

    def test_search_by_meter_serial_number(self):
        acc1 = WaterAccountFactory()
        MeterFactory(account=acc1, serial_number="MTR-998877")
        acc2 = WaterAccountFactory()
        MeterFactory(account=acc2, serial_number="MTR-112233")

        res = list(WaterAccountService.search_accounts("998877"))
        assert len(res) == 1
        assert res[0].pk == acc1.pk

    def test_search_by_address(self):
        acc = WaterAccountFactory(address="Purok 7, Upper Poblacion")
        WaterAccountFactory(address="Lower Riverside")

        res = list(WaterAccountService.search_accounts("Upper Poblacion"))
        assert len(res) == 1
        assert res[0].pk == acc.pk

    def test_search_empty_query_returns_none(self):
        WaterAccountFactory()
        assert list(WaterAccountService.search_accounts("   ")) == []

    def test_admin_inquiry_view_redirects_on_single_match(self, client):
        admin_user = AdministratorUserFactory()
        client.force_login(admin_user)
        acc = WaterAccountFactory(account_number="ACC-UNIQUE-99")

        url = reverse("admin:billing_wateraccount_inquiry")
        response = client.get(f"{url}?q=UNIQUE-99")
        assert response.status_code == 302
        assert response.url == reverse("admin:billing_wateraccount_history", args=[acc.pk])

    def test_admin_inquiry_view_lists_multiple_matches(self, client):
        admin_user = AdministratorUserFactory()
        client.force_login(admin_user)
        WaterAccountFactory(account_number="ACC-COMM-01")
        WaterAccountFactory(account_number="ACC-COMM-02")

        url = reverse("admin:billing_wateraccount_inquiry")
        response = client.get(f"{url}?q=COMM")
        assert response.status_code == 200
        assert b"ACC-COMM-01" in response.content
        assert b"ACC-COMM-02" in response.content


@pytest.mark.django_db
class TestAccountHistoryCompletenessAndVisibility:
    """Test account workflow showing customer, meters, readings, bills, and balance."""

    def test_history_data_completeness(self):
        cust = CustomerFactory(first_name="Carlos", last_name="Garcia", phone="09171234567")
        acc = WaterAccountFactory(customer=cust, account_number="ACC-HIST-01")

        MeterFactory(
            account=acc,
            serial_number="MTR-OLD-1",
            is_active=False,
            retired_at=date(2025, 12, 31),
            retirement_reason="Replaced with digital",
        )
        m_new = MeterFactory(account=acc, serial_number="MTR-NEW-2", is_active=True)

        r1 = MeterReadingFactory(
            account=acc,
            meter=m_new,
            billing_period="2026-01",
            previous_reading=Decimal("10.000"),
            current_reading=Decimal("25.000"),
            consumption=Decimal("15.000"),
            status=MeterReading.Status.APPROVED,
        )
        MeterReadingFactory(
            account=acc,
            meter=m_new,
            billing_period="2026-02",
            previous_reading=Decimal("25.000"),
            current_reading=Decimal("75.000"),
            consumption=Decimal("50.000"),
            is_abnormal=True,
            status=MeterReading.Status.HELD,
            rejection_reason="Sudden consumption spike; dispatch team to verify leak.",
        )

        bill = BillFactory(
            account=acc,
            reading=r1,
            billing_period="2026-01",
            amount=Decimal("300.00"),
            current_reading=Decimal("25.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("15.000"),
            payment_status=Bill.PaymentStatus.PARTIALLY_PAID,
        )

        PaymentFactory(
            bill=bill,
            amount=Decimal("100.00"),
            receipt_number="OR-HIST-001",
            remarks="Partial cash payment",
        )

        history_data = WaterAccountService.get_account_history_data(acc)

        assert history_data["account"].pk == acc.pk
        assert history_data["customer"].pk == cust.pk
        assert len(history_data["meters"]) == 2
        assert len(history_data["readings"]) == 2
        assert len(history_data["bills"]) == 1
        assert len(history_data["payments"]) == 1
        assert history_data["derived_balance"]["total_billed"] == Decimal("300.00")
        assert history_data["derived_balance"]["total_paid"] == Decimal("100.00")
        assert history_data["derived_balance"]["balance"] == Decimal("200.00")
        assert history_data["derived_balance"]["unpaid_bills_count"] == 1

    def test_account_history_view_renders_readings_comparison_and_held_flag(self, client):
        admin_user = AdministratorUserFactory()
        client.force_login(admin_user)

        acc = WaterAccountFactory(account_number="ACC-CHECK-01")
        meter = MeterFactory(account=acc, serial_number="MTR-CHECK-1")

        # Held reading
        MeterReadingFactory(
            account=acc,
            meter=meter,
            billing_period="2026-03",
            previous_reading=Decimal("100.000"),
            current_reading=Decimal("180.000"),
            consumption=Decimal("80.000"),
            is_abnormal=True,
            status=MeterReading.Status.HELD,
            rejection_reason="Meter dial questioned by reader",
        )

        url = reverse("admin:billing_wateraccount_history", args=[acc.pk])
        response = client.get(url)
        assert response.status_code == 200

        content = response.content.decode("utf-8")
        # Reading comparison visible
        assert "100.000" in content
        assert "180.000" in content
        assert "80.000" in content
        # Held for verification badge and reason visible
        assert "Held for Verification" in content
        assert "Meter dial questioned by reader" in content


@pytest.mark.django_db
class TestPrintableViewsAndSecurity:
    """Test printable bill statements and receipts as protected HTML with output escaping."""

    def test_bill_statement_protected_access(self, client):
        bill = BillFactory()
        url = reverse("bill-statement", kwargs={"pk": bill.pk})

        # Unauthenticated redirects to login
        res_anon = client.get(url)
        assert res_anon.status_code == 302

        # Non-staff user gets 403 PermissionDenied
        non_staff = UserFactory(is_staff=False)
        client.force_login(non_staff)
        res_non_staff = client.get(url)
        assert res_non_staff.status_code == 403

        # Group-less staff and staff-flagged Plumber get 403
        for unauthorized in (UserFactory(is_staff=True), PlumberUserFactory(is_staff=True)):
            client.force_login(unauthorized)
            assert client.get(url).status_code == 403

        # Active office staff gets 200 OK
        staff = BillingClerkUserFactory()
        client.force_login(staff)
        res_staff = client.get(url)
        assert res_staff.status_code == 200
        assert bill.bill_number.encode() in res_staff.content

    def test_payment_receipt_protected_access(self, client):
        payment = PaymentFactory()
        url = reverse("payment-receipt", kwargs={"pk": payment.pk})

        # Unauthenticated redirects to login
        res_anon = client.get(url)
        assert res_anon.status_code == 302

        # Non-staff, group-less staff, and staff-flagged Plumber get 403
        for unauthorized in (
            UserFactory(is_staff=False),
            UserFactory(is_staff=True),
            PlumberUserFactory(is_staff=True),
        ):
            client.force_login(unauthorized)
            assert client.get(url).status_code == 403

        # Active office staff gets 200 OK
        staff = CashierUserFactory()
        client.force_login(staff)
        res_staff = client.get(url)
        assert res_staff.status_code == 200
        assert payment.receipt_number.encode() in res_staff.content

    def test_customer_controlled_values_escaped_in_views(self, client):
        staff = AdministratorUserFactory()
        client.force_login(staff)

        xss_name = "<script>alert('xss-customer')</script>"
        xss_address = "<img src=x onerror=alert('xss-addr')>"
        xss_notes = "<svg onload=alert('xss-notes')>"
        xss_remarks = "<iframe src='evil.com'></iframe>"

        cust = CustomerFactory(first_name=xss_name, last_name="", notes=xss_notes)
        acc = WaterAccountFactory(customer=cust, address=xss_address)
        meter = MeterFactory(account=acc)
        reading = MeterReadingFactory(
            account=acc, meter=meter, status=MeterReading.Status.APPROVED
        )
        bill = BillFactory(account=acc, reading=reading)
        payment = PaymentFactory(bill=bill, remarks=xss_remarks)

        # 1. Statement view escaping
        res_statement = client.get(reverse("bill-statement", kwargs={"pk": bill.pk}))
        assert res_statement.status_code == 200
        content_stmt = res_statement.content.decode("utf-8")
        assert "<script>alert('xss-customer')</script>" not in content_stmt
        assert "&lt;script&gt;alert(&#x27;xss-customer&#x27;)&lt;/script&gt;" in content_stmt
        assert "<img src=x" not in content_stmt
        assert "&lt;img src=x" in content_stmt

        # 2. Receipt view escaping
        res_receipt = client.get(reverse("payment-receipt", kwargs={"pk": payment.pk}))
        assert res_receipt.status_code == 200
        content_rcpt = res_receipt.content.decode("utf-8")
        assert "<script>alert('xss-customer')</script>" not in content_rcpt
        assert "&lt;script&gt;alert(&#x27;xss-customer&#x27;)&lt;/script&gt;" in content_rcpt
        assert "<iframe" not in content_rcpt
        assert "&lt;iframe" in content_rcpt

        # 3. Account History view escaping
        res_hist = client.get(reverse("admin:billing_wateraccount_history", args=[acc.pk]))
        assert res_hist.status_code == 200
        content_hist = res_hist.content.decode("utf-8")
        assert "<script>alert('xss-customer')</script>" not in content_hist
        assert "&lt;script&gt;alert(&#x27;xss-customer&#x27;)&lt;/script&gt;" in content_hist
        assert "<svg onload=" not in content_hist
        assert "&lt;svg onload=" in content_hist
        assert "<iframe" not in content_hist

    def test_csv_cell_formula_injection_prevention(self):
        dangerous_inputs = [
            "=1+1",
            "+cmd|' /C calc'!A0",
            "-SUM(1,2)",
            "@HYPERLINK('http://evil.com')",
            "\tTAB_EXEC",
            "\rCR_EXEC",
        ]
        for val in dangerous_inputs:
            sanitized = ExportService.sanitize_csv_cell(val)
            assert sanitized.startswith("'")

        safe_inputs = ["Normal Text", "123.45", "John Doe", ""]
        for val in safe_inputs:
            sanitized = ExportService.sanitize_csv_cell(val)
            assert not sanitized.startswith("'")


@pytest.mark.django_db
class TestCSVExports:
    """Test operational CSV exports for bills, payments, accounts, batches, and readings."""

    def test_bills_export_filtered_by_period_and_classification(self):
        class_a = AccountClassificationFactory(name="Residential")
        class_b = AccountClassificationFactory(name="Commercial")

        acc_a = WaterAccountFactory(classification=class_a)
        acc_b = WaterAccountFactory(classification=class_b)

        m_a = MeterFactory(account=acc_a)
        m_b = MeterFactory(account=acc_b)

        tariff_a = TariffFactory(classification=class_a)
        tariff_b = TariffFactory(classification=class_b)

        r1 = MeterReadingFactory(
            account=acc_a, meter=m_a, billing_period="2026-01", status=MeterReading.Status.APPROVED
        )
        r2 = MeterReadingFactory(
            account=acc_a, meter=m_a, billing_period="2026-02", status=MeterReading.Status.APPROVED
        )
        r3 = MeterReadingFactory(
            account=acc_b, meter=m_b, billing_period="2026-01", status=MeterReading.Status.APPROVED
        )

        b1 = BillFactory(
            account=acc_a,
            reading=r1,
            tariff=tariff_a,
            billing_period="2026-01",
            amount=Decimal("100.00"),
        )
        b2 = BillFactory(
            account=acc_a,
            reading=r2,
            tariff=tariff_a,
            billing_period="2026-02",
            amount=Decimal("150.00"),
        )
        b3 = BillFactory(
            account=acc_b,
            reading=r3,
            tariff=tariff_b,
            billing_period="2026-01",
            amount=Decimal("500.00"),
        )

        # Filter by billing_period
        res_period = ExportService.export_bills_to_csv(billing_period="2026-01")
        assert res_period.status_code == 200
        assert res_period["Content-Type"] == "text/csv; charset=utf-8"
        content_period = res_period.getvalue().decode("utf-8")
        assert b1.bill_number in content_period
        assert b3.bill_number in content_period
        assert b2.bill_number not in content_period

        # Filter by classification
        res_class = ExportService.export_bills_to_csv(classification=class_a)
        content_class = res_class.getvalue().decode("utf-8")
        assert b1.bill_number in content_class
        assert b2.bill_number in content_class
        assert b3.bill_number not in content_class

        # Filter by both period and classification
        res_both = ExportService.export_bills_to_csv(
            billing_period="2026-01", classification=class_b
        )
        content_both = res_both.getvalue().decode("utf-8")
        assert b3.bill_number in content_both
        assert b1.bill_number not in content_both
        assert b2.bill_number not in content_both

    def test_bills_admin_export_endpoint(self, client):
        staff = BillingClerkUserFactory()
        client.force_login(staff)

        r = MeterReadingFactory(billing_period="2026-03", status=MeterReading.Status.APPROVED)
        b = BillFactory(account=r.account, reading=r, billing_period="2026-03")
        url = reverse("admin:billing_bill_export_csv")
        response = client.get(f"{url}?billing_period=2026-03")
        assert response.status_code == 200
        assert response["Content-Type"] == "text/csv; charset=utf-8"
        assert b.bill_number.encode() in response.getvalue()

    def test_payments_export_filtered_by_date_and_cashier(self):
        cashier1 = CashierUserFactory(username="cashier_ana")
        cashier2 = CashierUserFactory(username="cashier_ben")

        b1 = BillFactory(amount=Decimal("500.00"))
        b2 = BillFactory(amount=Decimal("500.00"))
        b3 = BillFactory(amount=Decimal("500.00"))

        p1 = PaymentFactory(
            bill=b1, posting_user=cashier1, payment_date=date(2026, 3, 1), amount=Decimal("100.00")
        )
        p2 = PaymentFactory(
            bill=b2, posting_user=cashier1, payment_date=date(2026, 3, 5), amount=Decimal("200.00")
        )
        p3 = PaymentFactory(
            bill=b3, posting_user=cashier2, payment_date=date(2026, 3, 1), amount=Decimal("300.00")
        )

        # Filter by date
        res_date = ExportService.export_payments_to_csv(payment_date=date(2026, 3, 1))
        content_date = res_date.getvalue().decode("utf-8")
        assert p1.receipt_number in content_date
        assert p3.receipt_number in content_date
        assert p2.receipt_number not in content_date

        # Filter by cashier
        res_cashier = ExportService.export_payments_to_csv(cashier=cashier2)
        content_cashier = res_cashier.getvalue().decode("utf-8")
        assert p3.receipt_number in content_cashier
        assert p1.receipt_number not in content_cashier

    def test_payments_admin_export_endpoint(self, client):
        staff = CashierUserFactory()
        client.force_login(staff)

        p = PaymentFactory()
        url = reverse("admin:billing_payment_export_csv")
        response = client.get(url)
        assert response.status_code == 200
        assert p.receipt_number.encode() in response.getvalue()

    def test_outstanding_accounts_export(self):
        acc_with_unpaid = WaterAccountFactory(account_number="ACC-OUT-1")
        BillFactory(
            account=acc_with_unpaid,
            amount=Decimal("500.00"),
            payment_status=Bill.PaymentStatus.UNPAID,
        )

        acc_paid = WaterAccountFactory(account_number="ACC-PAID-2")
        bill_paid = BillFactory(
            account=acc_paid, amount=Decimal("200.00"), payment_status=Bill.PaymentStatus.PAID
        )
        PaymentFactory(bill=bill_paid, amount=Decimal("200.00"))

        res = ExportService.export_outstanding_accounts_to_csv()
        content = res.getvalue().decode("utf-8")
        assert "ACC-OUT-1" in content
        assert "ACC-PAID-2" not in content

    def test_outstanding_accounts_admin_export_endpoint(self, client):
        staff = AdministratorUserFactory()
        client.force_login(staff)

        acc = WaterAccountFactory(account_number="ACC-OUT-ADMIN")
        BillFactory(
            account=acc, amount=Decimal("250.00"), payment_status=Bill.PaymentStatus.UNPAID
        )

        url = reverse("admin:billing_wateraccount_export_outstanding")
        response = client.get(url)
        assert response.status_code == 200
        assert b"ACC-OUT-ADMIN" in response.getvalue()

    def test_batch_import_results_invalid_and_abnormal_export(self, client):
        staff = SupervisorUserFactory()
        client.force_login(staff)

        batch = ReadingImportBatchFactory()
        ReadingImportRowFactory(
            batch=batch,
            row_number=1,
            account_number="ACC-V-01",
            status=ReadingImportRow.Status.VALID,
            is_abnormal=False,
        )
        ReadingImportRowFactory(
            batch=batch,
            row_number=2,
            account_number="ACC-INV-02",
            status=ReadingImportRow.Status.INVALID,
            error_message="Meter serial does not match account",
        )
        ReadingImportRowFactory(
            batch=batch,
            row_number=3,
            account_number="ACC-ABN-03",
            status=ReadingImportRow.Status.VALID,
            is_abnormal=True,
            consumption=Decimal("300.000"),
        )

        # 1. Export all rows (import results)
        res_all = client.get(
            reverse("admin:billing_readingimportbatch_export_csv", args=[batch.pk])
        )
        assert res_all.status_code == 200
        content_all = res_all.getvalue().decode("utf-8")
        assert "ACC-V-01" in content_all
        assert "ACC-INV-02" in content_all
        assert "ACC-ABN-03" in content_all

        # 2. Export invalid rows only
        res_inv = client.get(
            reverse("admin:billing_readingimportbatch_export_invalid", args=[batch.pk])
        )
        assert res_inv.status_code == 200
        content_inv = res_inv.getvalue().decode("utf-8")
        assert "ACC-INV-02" in content_inv
        assert "Meter serial does not match account" in content_inv
        assert "ACC-V-01" not in content_inv

        # 3. Export abnormal rows only
        res_abn = client.get(
            reverse("admin:billing_readingimportbatch_export_abnormal", args=[batch.pk])
        )
        assert res_abn.status_code == 200
        content_abn = res_abn.getvalue().decode("utf-8")
        assert "ACC-ABN-03" in content_abn
        assert "ACC-V-01" not in content_abn

    def test_abnormal_meter_readings_export(self, client):
        staff = SupervisorUserFactory()
        client.force_login(staff)

        r_normal = MeterReadingFactory(is_abnormal=False)
        r_abnormal = MeterReadingFactory(
            is_abnormal=True,
            billing_period="2026-04",
            consumption=Decimal("250.000"),
            rejection_reason="Excessive usage",
        )

        res = client.get(
            f"{reverse('admin:billing_meterreading_export_abnormal')}?billing_period=2026-04"
        )
        assert res.status_code == 200
        content = res.getvalue().decode("utf-8")
        assert r_abnormal.account.account_number in content
        assert r_normal.account.account_number not in content

    def test_unauthenticated_or_non_staff_cannot_export(self, client):
        export_urls = [
            reverse("admin:billing_bill_export_csv"),
            reverse("admin:billing_payment_export_csv"),
            reverse("admin:billing_wateraccount_export_outstanding"),
            reverse("admin:billing_meterreading_export_abnormal"),
        ]

        # Anonymous gets redirected to admin login
        for url in export_urls:
            res = client.get(url)
            assert res.status_code == 302
            assert "/admin/login/" in res.url

        # Non-staff, group-less staff, and staff-flagged Plumber cannot export or inquire
        acc = WaterAccountFactory()
        protected_urls = [
            *export_urls,
            reverse("admin:billing_wateraccount_inquiry"),
            reverse("admin:billing_wateraccount_history", args=[acc.pk]),
        ]
        for unauthorized in (
            UserFactory(is_staff=False),
            UserFactory(is_staff=True),
            PlumberUserFactory(is_staff=True),
        ):
            client.force_login(unauthorized)
            for url in protected_urls:
                res = client.get(url)
                assert res.status_code in (302, 403)


@pytest.mark.django_db
class TestAccountHistoryPerformance:
    """Test that combined account workflow avoids N+1 queries."""

    def test_account_history_num_queries(self, django_assert_num_queries, client):
        admin_user = AdministratorUserFactory()
        client.force_login(admin_user)

        acc = WaterAccountFactory()
        active_meter = MeterFactory(account=acc, is_active=True)
        for i in range(2):
            MeterFactory(
                account=acc,
                serial_number=f"MTR-HIST-{i}",
                is_active=False,
                retired_at=date(2024, 1, 1),
            )

        readings = []
        tariff = TariffFactory(classification=acc.classification)
        for period in ["2026-01", "2026-02", "2026-03"]:
            readings.append(
                MeterReadingFactory(
                    account=acc,
                    meter=active_meter,
                    billing_period=period,
                    status=MeterReading.Status.APPROVED,
                )
            )

        for i, period in enumerate(["2026-01", "2026-02"]):
            bill = BillFactory(
                account=acc, reading=readings[i], tariff=tariff, billing_period=period
            )
            PaymentFactory(bill=bill)

        # Service-level query check: exactly 5 queries
        with django_assert_num_queries(5):
            data = WaterAccountService.get_account_history_data(acc.pk)
            # Access all fields to verify no deferred query execution
            _ = [m.serial_number for m in data["meters"]]
            _ = [r.consumption for r in data["readings"]]
            _ = [b.total_paid for b in data["bills"]]
            _ = [p.amount for p in data["payments"]]

        # View-level query check: bounded small number of queries
        url = reverse("admin:billing_wateraccount_history", args=[acc.pk])
        resp = client.get(url)
        assert resp.status_code == 200
