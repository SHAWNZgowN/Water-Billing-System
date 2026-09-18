from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.billing.models import Bill, MeterReading
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    BillFactory,
    BillingClerkUserFactory,
    CustomerFactory,
    MeterFactory,
    MeterReadingFactory,
    TariffBracketFactory,
    TariffFactory,
    UserFactory,
    WaterAccountFactory,
)


@pytest.mark.django_db
class TestPrintableBillingStatements:
    @pytest.fixture
    def sample_bill(self):
        customer = CustomerFactory(
            first_name="Juan",
            last_name="Dela Cruz",
            organization_name="",
            address="Poblacion Upper",
        )
        classification = AccountClassificationFactory(name="Residential")
        account = WaterAccountFactory(
            customer=customer,
            classification=classification,
            account_number="ACC-1001",
            address="Poblacion Upper, House 42",
            barangay="Poblacion",
        )
        meter = MeterFactory(account=account, serial_number="MTR-998877", size="1/2 inch")
        tariff = TariffFactory(
            classification=classification,
            name="Residential Standard 2026",
            effective_date=date(2026, 1, 1),
            base_charge=Decimal("30.00"),
        )
        TariffBracketFactory(
            tariff=tariff,
            tier_order=1,
            lower_bound=Decimal("0.000"),
            upper_bound=Decimal("10.000"),
            rate=Decimal("15.00"),
        )
        TariffBracketFactory(
            tariff=tariff,
            tier_order=2,
            lower_bound=Decimal("10.000"),
            upper_bound=None,
            rate=Decimal("20.00"),
        )
        reading = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 20),
            current_reading=Decimal("18.500"),
            previous_reading=Decimal("5.000"),
            consumption=Decimal("13.500"),
            status=MeterReading.Status.APPROVED,
        )
        clerk = BillingClerkUserFactory(username="clerk_anna")
        bill = BillFactory(
            bill_number="BIL-202601-ACC-1001",
            account=account,
            reading=reading,
            tariff=tariff,
            billing_period="2026-01",
            current_reading=Decimal("18.500"),
            previous_reading=Decimal("5.000"),
            consumption=Decimal("13.500"),
            amount=Decimal("250.00"),
            tariff_snapshot={
                "tariff_id": tariff.pk,
                "tariff_name": tariff.name,
                "classification": classification.name,
                "effective_date": "2026-01-01",
                "end_date": None,
                "base_charge": "30.00",
                "brackets": [
                    {
                        "tier": 1,
                        "lower_bound": "0.000",
                        "upper_bound": "10.000",
                        "rate": "15.00",
                        "consumption": "10.000",
                        "amount": "150.00",
                    },
                    {
                        "tier": 2,
                        "lower_bound": "10.000",
                        "upper_bound": None,
                        "rate": "20.00",
                        "consumption": "3.500",
                        "amount": "70.00",
                    },
                ],
                "total_amount": "250.00",
            },
            issuing_user=clerk,
            payment_status=Bill.PaymentStatus.UNPAID,
        )
        return bill

    def test_unauthenticated_user_cannot_access_statement(self, client, sample_bill):
        url = reverse("bill-statement", kwargs={"pk": sample_bill.pk})
        response = client.get(url)
        # Redirect to login
        assert response.status_code == 302
        assert "/admin/login/" in response.url or "/login/" in response.url

    def test_non_staff_user_forbidden(self, client, sample_bill):
        non_staff = UserFactory(is_staff=False)
        client.force_login(non_staff)

        url = reverse("bill-statement", kwargs={"pk": sample_bill.pk})
        response = client.get(url)
        assert response.status_code == 403

    def test_staff_user_can_access_statement(self, client, sample_bill):
        staff = BillingClerkUserFactory()
        client.force_login(staff)

        url = reverse("bill-statement", kwargs={"pk": sample_bill.pk})
        response = client.get(url)
        assert response.status_code == 200
        assert "text/html" in response["Content-Type"]

    def test_statement_contains_all_required_account_and_financial_data(self, client, sample_bill):
        staff = BillingClerkUserFactory()
        client.force_login(staff)

        url = reverse("bill-statement", kwargs={"pk": sample_bill.pk})
        response = client.get(url)
        content = response.content.decode("utf-8")

        # Statement and Bill Number
        assert "BIL-202601-ACC-1001" in content
        assert "2026-01" in content

        # Account details
        assert "ACC-1001" in content
        assert "Juan Dela Cruz" in content
        assert "Poblacion Upper, House 42" in content
        assert "Poblacion" in content
        assert "Residential" in content

        # Meter & Reading details
        assert "MTR-998877" in content
        assert "18.500" in content
        assert "5.000" in content
        assert "13.500" in content

        # Tariff & Calculation details
        assert "Residential Standard 2026" in content
        assert "30.00" in content  # Base charge
        assert "15.00" in content  # Tier 1 rate
        assert "20.00" in content  # Tier 2 rate
        assert "250.00" in content  # Total amount due

        # Payment status
        assert "Unpaid" in content

    def test_statement_escapes_customer_controlled_values(self, client):
        customer = CustomerFactory(
            first_name="<b>Hacked</b>",
            last_name="<script>alert(1)</script>",
            organization_name="<img src=x onerror=alert('org')>",
            address="<script>alert('addr')</script>",
        )
        account = WaterAccountFactory(
            customer=customer,
            account_number="ACC-XSS",
            address="<script>alert('account_addr')</script>",
            barangay="<script>alert('brgy')</script>",
        )
        meter = MeterFactory(account=account)
        tariff = TariffFactory(classification=account.classification)
        TariffBracketFactory(tariff=tariff)
        reading = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            status=MeterReading.Status.APPROVED,
        )
        bill = BillFactory(
            account=account,
            reading=reading,
            tariff=tariff,
            billing_period="2026-01",
        )

        staff = BillingClerkUserFactory()
        client.force_login(staff)

        url = reverse("bill-statement", kwargs={"pk": bill.pk})
        response = client.get(url)
        content = response.content.decode("utf-8")

        # HTML-escaped check: raw scripts should NOT appear
        assert "<script>alert('xss')</script>" not in content
        assert "<script>alert(1)</script>" not in content
        assert "<script>alert('addr')</script>" not in content
        assert "<script>alert('account_addr')</script>" not in content
        assert "<script>alert('brgy')</script>" not in content

        # Escaped entities should appear
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in content or "&lt;img" in content

    def test_no_pdf_generation_introduced(self):
        """Ensure no binary PDF library or generation code was introduced."""
        import sys

        assert "reportlab" not in sys.modules
        assert "weasyprint" not in sys.modules
        assert "pypdf" not in sys.modules
