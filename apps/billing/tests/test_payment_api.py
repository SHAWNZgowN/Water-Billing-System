from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.billing.models import Bill, MeterReading
from apps.billing.tests.factories import (
    BillFactory,
    BillingClerkUserFactory,
    CashierUserFactory,
    MeterFactory,
    MeterReadingFactory,
    PaymentFactory,
    SupervisorUserFactory,
    TariffFactory,
    WaterAccountFactory,
)


@pytest.mark.django_db
class TestPaymentAPI:
    def test_cashier_can_post_payment_via_api(self):
        cashier = CashierUserFactory()
        client = APIClient()
        client.force_authenticate(user=cashier)

        bill = BillFactory(amount=Decimal("400.00"), payment_status=Bill.PaymentStatus.UNPAID)

        url = reverse("payment-list")
        payload = {
            "bill": bill.pk,
            "amount": "150.00",
            "receipt_number": "OR-API-01",
            "payment_date": "2026-02-20",
            "remarks": "API posted",
        }
        response = client.post(url, payload)
        assert response.status_code == 201
        data = response.data
        assert data["receipt_number"] == "OR-API-01"
        assert data["amount"] == "150.00"
        assert data["bill"] == bill.pk

        bill.refresh_from_db()
        assert bill.payment_status == Bill.PaymentStatus.PARTIALLY_PAID
        assert bill.balance == Decimal("250.00")

    def test_billing_clerk_forbidden_from_posting_via_api(self):
        clerk = BillingClerkUserFactory()
        client = APIClient()
        client.force_authenticate(user=clerk)

        bill = BillFactory(amount=Decimal("400.00"))
        url = reverse("payment-list")
        payload = {
            "bill": bill.pk,
            "amount": "150.00",
            "receipt_number": "OR-API-CLERK",
        }
        response = client.post(url, payload)
        assert response.status_code == 403

    def test_supervisor_forbidden_from_posting_via_api(self):
        supervisor = SupervisorUserFactory()
        client = APIClient()
        client.force_authenticate(user=supervisor)

        bill = BillFactory(amount=Decimal("400.00"))
        url = reverse("payment-list")
        payload = {
            "bill": bill.pk,
            "amount": "150.00",
            "receipt_number": "OR-API-SUPER",
        }
        response = client.post(url, payload)
        assert response.status_code == 403

    def test_api_rejects_overpayment(self):
        cashier = CashierUserFactory()
        client = APIClient()
        client.force_authenticate(user=cashier)

        bill = BillFactory(amount=Decimal("100.00"))
        url = reverse("payment-list")
        payload = {
            "bill": bill.pk,
            "amount": "100.01",
            "receipt_number": "OR-API-OVER",
        }
        response = client.post(url, payload)
        assert response.status_code == 400

    def test_delete_payment_denied_via_api(self):
        cashier = CashierUserFactory()
        client = APIClient()
        client.force_authenticate(user=cashier)

        payment = PaymentFactory()
        url = reverse("payment-detail", args=[payment.pk])
        response = client.delete(url)
        assert response.status_code == 403

    def test_account_unpaid_bills_api_endpoint(self):
        cashier = CashierUserFactory()
        client = APIClient()
        client.force_authenticate(user=cashier)

        account = WaterAccountFactory(account_number="ACC-API-UNPAID")
        tariff = TariffFactory(classification=account.classification)
        meter = MeterFactory(account=account)
        r1 = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            status=MeterReading.Status.APPROVED,
        )
        b1 = BillFactory(
            account=account,
            reading=r1,
            tariff=tariff,
            billing_period="2026-01",
            amount=Decimal("250.00"),
            payment_status=Bill.PaymentStatus.UNPAID,
        )
        r2 = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-02",
            status=MeterReading.Status.APPROVED,
        )
        b2 = BillFactory(
            account=account,
            reading=r2,
            tariff=tariff,
            billing_period="2026-02",
            amount=Decimal("350.00"),
            payment_status=Bill.PaymentStatus.UNPAID,
        )

        url = reverse("account-unpaid-bills", args=[account.account_number])
        response = client.get(url)
        assert response.status_code == 200
        data = response.data
        assert data["account_number"] == "ACC-API-UNPAID"
        assert data["customer_name"] == account.customer.full_name
        assert data["total_balance"] == "600.00"
        assert len(data["unpaid_bills"]) == 2
        bill_numbers = {u["bill_number"] for u in data["unpaid_bills"]}
        assert bill_numbers == {b1.bill_number, b2.bill_number}
