from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from apps.billing.models import Payment
from apps.billing.tests.factories import (
    BillFactory,
    CashierUserFactory,
    CustomerFactory,
    PaymentFactory,
    WaterAccountFactory,
)


@pytest.mark.django_db
class TestPaymentModelBasics:
    def test_payment_creation_and_string(self):
        bill = BillFactory(amount=Decimal("200.00"))
        cashier = CashierUserFactory()
        payment = Payment.objects.create(
            bill=bill,
            amount=Decimal("100.00"),
            receipt_number="OR-12345",
            payment_date=date(2026, 2, 1),
            posting_user=cashier,
            remarks="Partial payment",
        )
        assert payment.pk is not None
        assert payment.account == bill.account
        assert payment.customer == bill.account.customer
        assert "OR #OR-12345" in str(payment)
        assert "₱100.00" in str(payment)

    def test_zero_payment_rejected(self):
        bill = BillFactory(amount=Decimal("200.00"))
        cashier = CashierUserFactory()
        with pytest.raises(ValidationError) as exc:
            Payment.objects.create(
                bill=bill,
                amount=Decimal("0.00"),
                receipt_number="OR-ZERO",
                posting_user=cashier,
            )
        assert "amount" in str(exc.value)

    def test_negative_payment_rejected(self):
        bill = BillFactory(amount=Decimal("200.00"))
        cashier = CashierUserFactory()
        with pytest.raises(ValidationError) as exc:
            Payment.objects.create(
                bill=bill,
                amount=Decimal("-50.00"),
                receipt_number="OR-NEG",
                posting_user=cashier,
            )
        assert "amount" in str(exc.value)

    def test_overpayment_rejected_by_clean(self):
        bill = BillFactory(amount=Decimal("150.00"))
        cashier = CashierUserFactory()
        with pytest.raises(ValidationError) as exc:
            Payment.objects.create(
                bill=bill,
                amount=Decimal("150.01"),
                receipt_number="OR-OVER",
                posting_user=cashier,
            )
        assert "exceeds remaining bill balance" in str(exc.value)

    def test_unique_receipt_number(self):
        bill = BillFactory(amount=Decimal("500.00"))
        cashier = CashierUserFactory()
        Payment.objects.create(
            bill=bill,
            amount=Decimal("100.00"),
            receipt_number="OR-DUP-1",
            posting_user=cashier,
        )
        with pytest.raises((ValidationError, IntegrityError)):
            Payment.objects.create(
                bill=bill,
                amount=Decimal("50.00"),
                receipt_number="OR-DUP-1",
                posting_user=cashier,
            )

    def test_payment_records_cannot_be_deleted(self):
        payment = PaymentFactory()
        with pytest.raises(ValidationError) as exc:
            payment.delete()
        assert "Payment records cannot be deleted" in str(exc.value)

    def test_payment_queryset_delete_blocked(self):
        PaymentFactory()
        with pytest.raises(ValidationError) as exc:
            Payment.objects.all().delete()
        assert "Payment records cannot be deleted" in str(exc.value)

    def test_payment_immutability(self):
        payment = PaymentFactory(amount=Decimal("50.00"))
        payment.amount = Decimal("60.00")
        with pytest.raises(ValidationError) as exc:
            payment.save()
        assert "immutable" in str(exc.value)

    def test_bill_delete_prevented_when_payments_exist(self):
        payment = PaymentFactory(amount=Decimal("50.00"))
        bill = payment.bill
        with pytest.raises(ValidationError) as exc:
            bill.delete()
        assert "Cannot delete a bill that has associated payments" in str(exc.value)

    def test_payment_history_resilient_to_master_data_changes(self):
        customer = CustomerFactory(first_name="OldFirst", last_name="OldLast")
        account = WaterAccountFactory(customer=customer, address="Old Address")
        bill = BillFactory(account=account, amount=Decimal("300.00"))
        cashier = CashierUserFactory()

        payment = Payment.objects.create(
            bill=bill,
            amount=Decimal("150.00"),
            receipt_number="OR-HIST-01",
            posting_user=cashier,
        )

        # Mutate master data
        customer.first_name = "NewFirst"
        customer.last_name = "NewLast"
        customer.save()
        account.address = "New Address"
        account.save()

        # Payment remains sound and accessible
        refreshed = Payment.objects.get(pk=payment.pk)
        assert refreshed.bill.account.customer.full_name == "NewFirst NewLast"
        assert refreshed.amount == Decimal("150.00")
        assert refreshed.receipt_number == "OR-HIST-01"


@pytest.mark.django_db
class TestPaymentQuerySetMethods:
    def test_queryset_filters(self):
        acc1 = WaterAccountFactory()
        acc2 = WaterAccountFactory()
        bill1 = BillFactory(account=acc1, amount=Decimal("200.00"))
        bill2 = BillFactory(account=acc2, amount=Decimal("300.00"))

        p1 = PaymentFactory(bill=bill1, amount=Decimal("50.00"), receipt_number="OR-Q1")
        p2 = PaymentFactory(bill=bill1, amount=Decimal("50.00"), receipt_number="OR-Q2")
        p3 = PaymentFactory(bill=bill2, amount=Decimal("100.00"), receipt_number="OR-Q3")

        assert set(Payment.objects.for_account(acc1)) == {p1, p2}
        assert set(Payment.objects.for_account(acc2)) == {p3}
        assert set(Payment.objects.for_bill(bill1)) == {p1, p2}
        assert list(Payment.objects.for_receipt("OR-Q1")) == [p1]
        assert Payment.objects.total_collected() == Decimal("200.00")
