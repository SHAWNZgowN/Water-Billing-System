from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection

from apps.billing.models import AuditLog, Bill, MeterReading, Payment, WaterAccount
from apps.billing.services import PaymentService
from apps.billing.tests.factories import (
    AdministratorUserFactory,
    BillFactory,
    BillingClerkUserFactory,
    CashierUserFactory,
    MeterFactory,
    MeterReadingFactory,
    PaymentFactory,
    SupervisorUserFactory,
    TariffFactory,
    UserFactory,
    WaterAccountFactory,
)


@pytest.mark.django_db
class TestPaymentServicePosting:
    @pytest.fixture
    def cashier(self):
        return CashierUserFactory()

    def test_full_payment_posting(self, cashier):
        bill = BillFactory(amount=Decimal("350.00"), payment_status=Bill.PaymentStatus.UNPAID)
        payment = PaymentService.post_payment(
            bill=bill,
            amount=Decimal("350.00"),
            receipt_number="OR-FULL-01",
            user=cashier,
            payment_date=date(2026, 2, 10),
            remarks="Full settlement",
        )

        assert payment.pk is not None
        assert payment.amount == Decimal("350.00")
        assert payment.receipt_number == "OR-FULL-01"
        assert payment.posting_user == cashier

        bill.refresh_from_db()
        assert bill.payment_status == Bill.PaymentStatus.PAID
        assert bill.total_paid == Decimal("350.00")
        assert bill.balance == Decimal("0.00")
        assert bill.remaining_balance == Decimal("0.00")

    def test_partial_payment_posting(self, cashier):
        bill = BillFactory(amount=Decimal("500.00"), payment_status=Bill.PaymentStatus.UNPAID)
        payment = PaymentService.post_payment(
            bill=bill,
            amount=Decimal("200.00"),
            receipt_number="OR-PART-01",
            user=cashier,
        )

        assert payment.amount == Decimal("200.00")
        bill.refresh_from_db()
        assert bill.payment_status == Bill.PaymentStatus.PARTIALLY_PAID
        assert bill.total_paid == Decimal("200.00")
        assert bill.balance == Decimal("300.00")

    def test_multiple_partial_payments_until_paid(self, cashier):
        bill = BillFactory(amount=Decimal("300.00"), payment_status=Bill.PaymentStatus.UNPAID)

        # 1st partial payment: 100
        PaymentService.post_payment(
            bill=bill,
            amount=Decimal("100.00"),
            receipt_number="OR-MULTI-1",
            user=cashier,
        )
        bill.refresh_from_db()
        assert bill.payment_status == Bill.PaymentStatus.PARTIALLY_PAID
        assert bill.balance == Decimal("200.00")

        # 2nd partial payment: 100
        PaymentService.post_payment(
            bill=bill,
            amount=Decimal("100.00"),
            receipt_number="OR-MULTI-2",
            user=cashier,
        )
        bill.refresh_from_db()
        assert bill.payment_status == Bill.PaymentStatus.PARTIALLY_PAID
        assert bill.balance == Decimal("100.00")

        # Final payment: 100
        PaymentService.post_payment(
            bill=bill,
            amount=Decimal("100.00"),
            receipt_number="OR-MULTI-3",
            user=cashier,
        )
        bill.refresh_from_db()
        assert bill.payment_status == Bill.PaymentStatus.PAID
        assert bill.balance == Decimal("0.00")
        assert bill.payments.count() == 3

    def test_overpayment_rejected(self, cashier):
        bill = BillFactory(amount=Decimal("250.00"), payment_status=Bill.PaymentStatus.UNPAID)
        with pytest.raises(ValidationError) as exc:
            PaymentService.post_payment(
                bill=bill,
                amount=Decimal("250.01"),
                receipt_number="OR-OVER-1",
                user=cashier,
            )
        assert "exceeds remaining bill balance" in str(exc.value)

        # Confirm partial then overpayment rejected
        PaymentService.post_payment(
            bill=bill,
            amount=Decimal("200.00"),
            receipt_number="OR-PART-OK",
            user=cashier,
        )
        bill.refresh_from_db()
        assert bill.balance == Decimal("50.00")

        with pytest.raises(ValidationError) as exc2:
            PaymentService.post_payment(
                bill=bill,
                amount=Decimal("50.01"),
                receipt_number="OR-OVER-2",
                user=cashier,
            )
        assert "exceeds remaining bill balance" in str(exc2.value)

    def test_zero_and_negative_amounts_rejected(self, cashier):
        bill = BillFactory(amount=Decimal("100.00"))

        with pytest.raises(ValidationError) as exc_zero:
            PaymentService.post_payment(
                bill=bill,
                amount=Decimal("0.00"),
                receipt_number="OR-ZERO",
                user=cashier,
            )
        assert "greater than zero" in str(exc_zero.value)

        with pytest.raises(ValidationError) as exc_neg:
            PaymentService.post_payment(
                bill=bill,
                amount=Decimal("-10.00"),
                receipt_number="OR-NEG",
                user=cashier,
            )
        assert "greater than zero" in str(exc_neg.value)

    def test_duplicate_receipt_number_rejected(self, cashier):
        bill = BillFactory(amount=Decimal("500.00"))
        PaymentService.post_payment(
            bill=bill,
            amount=Decimal("100.00"),
            receipt_number="OR-UNIQUE-1",
            user=cashier,
        )

        with pytest.raises(ValidationError) as exc:
            PaymentService.post_payment(
                bill=bill,
                amount=Decimal("50.00"),
                receipt_number="OR-UNIQUE-1",
                user=cashier,
            )
        assert "already exists" in str(exc.value)

    def test_blank_receipt_number_rejected(self, cashier):
        bill = BillFactory(amount=Decimal("200.00"))
        with pytest.raises(ValidationError) as exc:
            PaymentService.post_payment(
                bill=bill,
                amount=Decimal("50.00"),
                receipt_number="   ",
                user=cashier,
            )
        assert "receipt_number" in str(exc.value)

    def test_audit_event_created_on_payment(self, cashier):
        bill = BillFactory(amount=Decimal("450.00"))
        payment = PaymentService.post_payment(
            bill=bill,
            amount=Decimal("150.00"),
            receipt_number="OR-AUDIT-01",
            user=cashier,
        )

        log = AuditLog.objects.filter(
            target_type="billing.Payment",
            target_id=payment.pk,
            action="post_payment",
        ).first()

        assert log is not None
        assert log.actor == cashier
        assert log.new_snapshot["payment_id"] == payment.pk
        assert log.new_snapshot["bill_id"] == bill.pk
        assert log.new_snapshot["receipt_number"] == "OR-AUDIT-01"
        assert log.new_snapshot["amount"] == "150.00"
        assert log.new_snapshot["bill_remaining_balance"] == "300.00"
        assert log.new_snapshot["bill_payment_status"] == Bill.PaymentStatus.PARTIALLY_PAID
        assert log.new_snapshot["posting_user"] == cashier.username


@pytest.mark.django_db
class TestPaymentTransactionalIntegrity:
    def test_posting_is_transaction_safe_and_atomic(self):
        cashier = CashierUserFactory()
        bill = BillFactory(amount=Decimal("200.00"), payment_status=Bill.PaymentStatus.UNPAID)

        # Simulate unexpected failure during AuditLog creation
        with patch(
            "apps.billing.services.payment.AuditLog.objects.create",
            side_effect=RuntimeError("Audit write failed"),
        ):
            with pytest.raises(RuntimeError):
                PaymentService.post_payment(
                    bill=bill,
                    amount=Decimal("100.00"),
                    receipt_number="OR-TX-FAIL",
                    user=cashier,
                )

        # Nothing should be committed
        bill.refresh_from_db()
        assert bill.payment_status == Bill.PaymentStatus.UNPAID
        assert Payment.objects.filter(receipt_number="OR-TX-FAIL").count() == 0
        assert bill.payments.count() == 0


@pytest.mark.django_db
class TestPaymentRolePermissions:
    def test_cashier_can_post_payment(self):
        cashier = CashierUserFactory()
        bill = BillFactory(amount=Decimal("100.00"))
        payment = PaymentService.post_payment(
            bill=bill,
            amount=Decimal("50.00"),
            receipt_number="OR-CASHIER-OK",
            user=cashier,
        )
        assert payment.pk is not None

    def test_administrator_can_post_payment(self):
        admin_user = AdministratorUserFactory()
        bill = BillFactory(amount=Decimal("100.00"))
        payment = PaymentService.post_payment(
            bill=bill,
            amount=Decimal("50.00"),
            receipt_number="OR-ADMIN-OK",
            user=admin_user,
        )
        assert payment.pk is not None

    def test_billing_clerk_cannot_post_payment(self):
        clerk = BillingClerkUserFactory()
        bill = BillFactory(amount=Decimal("100.00"))
        with pytest.raises(PermissionDenied) as exc:
            PaymentService.post_payment(
                bill=bill,
                amount=Decimal("50.00"),
                receipt_number="OR-CLERK-FAIL",
                user=clerk,
            )
        assert "Only cashiers or administrators" in str(exc.value)

    def test_supervisor_cannot_post_payment(self):
        supervisor = SupervisorUserFactory()
        bill = BillFactory(amount=Decimal("100.00"))
        with pytest.raises(PermissionDenied) as exc:
            PaymentService.post_payment(
                bill=bill,
                amount=Decimal("50.00"),
                receipt_number="OR-SUPER-FAIL",
                user=supervisor,
            )
        assert "Only cashiers or administrators" in str(exc.value)

    def test_regular_staff_cannot_post_payment(self):
        staff = UserFactory(is_staff=True)
        bill = BillFactory(amount=Decimal("100.00"))
        with pytest.raises(PermissionDenied) as exc:
            PaymentService.post_payment(
                bill=bill,
                amount=Decimal("50.00"),
                receipt_number="OR-STAFF-FAIL",
                user=staff,
            )
        assert "Only cashiers or administrators" in str(exc.value)

    def test_clerk_with_explicit_cashier_group_allowed(self):
        clerk = BillingClerkUserFactory()
        cashier_group, _ = Group.objects.get_or_create(name="Cashier")
        clerk.groups.add(cashier_group)

        bill = BillFactory(amount=Decimal("100.00"))
        payment = PaymentService.post_payment(
            bill=bill,
            amount=Decimal("50.00"),
            receipt_number="OR-DUAL-ROLE",
            user=clerk,
        )
        assert payment.pk is not None


@pytest.mark.django_db
class TestDerivedBalances:
    def test_no_mutable_balance_column_in_database_tables(self):
        """AC: Bill and account balances are derived from Bill totals less posted Payments;
        no mutable balance field is introduced."""
        with connection.cursor() as cursor:
            # Check bill columns
            bill_columns = [
                col.name for col in connection.introspection.get_table_description(cursor, "bill")
            ]
            assert "balance" not in bill_columns, "Mutable 'balance' column found on bill table!"

            # Check water_account columns
            account_columns = [
                col.name
                for col in connection.introspection.get_table_description(cursor, "water_account")
            ]
            assert "balance" not in account_columns, (
                "Mutable 'balance' column found on water_account table!"
            )

    def test_bill_derived_balance(self):
        cashier = CashierUserFactory()
        bill = BillFactory(amount=Decimal("1000.00"))
        assert bill.total_paid == Decimal("0.00")
        assert bill.balance == Decimal("1000.00")
        assert bill.remaining_balance == Decimal("1000.00")

        PaymentService.post_payment(bill, Decimal("300.00"), "OR-BAL-1", cashier)
        bill.refresh_from_db()
        assert bill.total_paid == Decimal("300.00")
        assert bill.balance == Decimal("700.00")
        assert bill.remaining_balance == Decimal("700.00")

    def test_account_derived_balance(self):
        cashier = CashierUserFactory()
        account = WaterAccountFactory()
        tariff = TariffFactory(classification=account.classification)
        meter = MeterFactory(account=account)
        r1 = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            status=MeterReading.Status.APPROVED,
        )
        bill1 = BillFactory(
            account=account,
            reading=r1,
            tariff=tariff,
            billing_period="2026-01",
            amount=Decimal("600.00"),
        )
        r2 = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-02",
            status=MeterReading.Status.APPROVED,
        )
        bill2 = BillFactory(
            account=account,
            reading=r2,
            tariff=tariff,
            billing_period="2026-02",
            amount=Decimal("400.00"),
        )

        assert account.total_billed == Decimal("1000.00")
        assert account.total_paid == Decimal("0.00")
        assert account.balance == Decimal("1000.00")

        # Pay 600 on bill 1
        PaymentService.post_payment(bill1, Decimal("600.00"), "OR-ACC-1", cashier)
        account.refresh_from_db()
        assert account.total_billed == Decimal("1000.00")
        assert account.total_paid == Decimal("600.00")
        assert account.balance == Decimal("400.00")

        # Pay 250 on bill 2
        PaymentService.post_payment(bill2, Decimal("250.00"), "OR-ACC-2", cashier)
        account.refresh_from_db()
        assert account.total_billed == Decimal("1000.00")
        assert account.total_paid == Decimal("850.00")
        assert account.balance == Decimal("150.00")

    def test_bill_queryset_with_balance_annotation(self):
        cashier = CashierUserFactory()
        bill = BillFactory(amount=Decimal("500.00"))
        PaymentService.post_payment(bill, Decimal("200.00"), "OR-ANNOT-1", cashier)

        annotated_bill = Bill.objects.with_balance().get(pk=bill.pk)
        assert annotated_bill._total_paid == Decimal("200.00")
        assert annotated_bill._remaining_balance == Decimal("300.00")
        assert annotated_bill.total_paid == Decimal("200.00")
        assert annotated_bill.balance == Decimal("300.00")

    def test_water_account_queryset_with_balances_annotation(self):
        cashier = CashierUserFactory()
        account = WaterAccountFactory()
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
            amount=Decimal("400.00"),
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
            amount=Decimal("300.00"),
        )

        PaymentService.post_payment(b1, Decimal("400.00"), "OR-ACC-AN-1", cashier)
        PaymentService.post_payment(b2, Decimal("100.00"), "OR-ACC-AN-2", cashier)

        annotated_account = WaterAccount.objects.with_balances().get(pk=account.pk)
        assert annotated_account._total_billed == Decimal("700.00")
        assert annotated_account._total_paid == Decimal("500.00")
        assert annotated_account._balance == Decimal("200.00")
        assert annotated_account.balance == Decimal("200.00")

    def test_get_unpaid_bills_for_account(self):
        cashier = CashierUserFactory()
        account = WaterAccountFactory()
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
            amount=Decimal("300.00"),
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
            amount=Decimal("400.00"),
        )
        r3 = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-03",
            status=MeterReading.Status.APPROVED,
        )
        b3 = BillFactory(
            account=account,
            reading=r3,
            tariff=tariff,
            billing_period="2026-03",
            amount=Decimal("500.00"),
        )

        # Pay b1 in full
        PaymentService.post_payment(b1, Decimal("300.00"), "OR-UNPAID-1", cashier)
        # Pay b2 partially
        PaymentService.post_payment(b2, Decimal("100.00"), "OR-UNPAID-2", cashier)
        # b3 remains unpaid

        unpaid = list(PaymentService.get_unpaid_bills_for_account(account))
        assert unpaid == [b2, b3]


@pytest.mark.django_db
class TestPaymentDeletionDenial:
    def test_ordinary_staff_cannot_delete_payments(self):
        payment = PaymentFactory()
        cashier = CashierUserFactory()
        with pytest.raises(PermissionDenied) as exc:
            PaymentService.delete_payment(payment, cashier)
        assert "Ordinary staff cannot delete payments" in str(exc.value)

    def test_billing_clerk_cannot_delete_payments(self):
        payment = PaymentFactory()
        clerk = BillingClerkUserFactory()
        with pytest.raises(PermissionDenied) as exc:
            PaymentService.delete_payment(payment, clerk)
        assert "Ordinary staff cannot delete payments" in str(exc.value)
