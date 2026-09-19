import logging
from datetime import date
from decimal import Decimal
from typing import Optional, Union

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from ..models import AuditLog, Bill, Payment, WaterAccount
from ..permissions import is_cashier_or_admin

logger = logging.getLogger(__name__)


class PaymentService:
    """Service layer for safe, transaction-guaranteed payment posting and balances."""

    @classmethod
    def check_cashier_permission(cls, user):
        """Verify that the user has cashier posting authority (Cashier or Administrator)."""
        if not is_cashier_or_admin(user):
            raise PermissionDenied("Only cashiers or administrators can post payments.")

    @classmethod
    @transaction.atomic
    def post_payment(
        cls,
        bill: Union[Bill, int],
        amount: Union[Decimal, float, str],
        receipt_number: str,
        user,
        payment_date: Optional[date] = None,
        remarks: str = "",
        check_permission: bool = True,
    ) -> Payment:
        """Post a full or partial payment to an outstanding bill.

        Enforces role permissions, input validation, strict concurrency locking,
        authoritative derived balance checks, payment status transitions, and audit logging.
        """
        if check_permission:
            cls.check_cashier_permission(user)

        # Validate receipt / reference number
        if receipt_number is None:
            raise ValidationError({"receipt_number": "Official receipt number is required."})
        receipt_str = str(receipt_number).strip()
        if not receipt_str:
            raise ValidationError({"receipt_number": "Official receipt number cannot be blank."})

        if Payment.objects.filter(receipt_number=receipt_str).exists():
            raise ValidationError(
                {"receipt_number": f"Payment with receipt number '{receipt_str}' already exists."}
            )

        # Validate payment amount
        try:
            dec_amount = Decimal(str(amount))
        except Exception as exc:
            raise ValidationError({"amount": f"Invalid payment amount '{amount}': {exc}"}) from exc

        if dec_amount <= Decimal("0.00"):
            raise ValidationError({"amount": "Payment amount must be greater than zero."})

        # Lock bill record to prevent race conditions and concurrent overpayments
        bill_id = bill.pk if isinstance(bill, Bill) else bill
        try:
            locked_bill = (
                Bill.objects.select_for_update()
                .select_related("account", "account__customer")
                .get(pk=bill_id)
            )
        except Bill.DoesNotExist as exc:
            raise ValidationError({"bill": f"Bill #{bill_id} does not exist."}) from exc

        # Lock existing payments for this bill to accurately evaluate remaining balance
        from django.db import models as db_models

        existing_paid = locked_bill.payments.select_for_update().aggregate(
            total=db_models.Sum("amount")
        )["total"] or Decimal("0.00")

        remaining_balance = locked_bill.amount - existing_paid
        if dec_amount > remaining_balance:
            raise ValidationError(
                {
                    "amount": (
                        f"Payment amount ₱{dec_amount} exceeds remaining bill balance of "
                        f"₱{remaining_balance}."
                    )
                }
            )

        eff_payment_date = payment_date or date.today()

        payment = Payment.objects.create(
            bill=locked_bill,
            amount=dec_amount,
            receipt_number=receipt_str,
            payment_date=eff_payment_date,
            posting_user=user,
            remarks=remarks.strip() if remarks else "",
        )

        new_remaining = remaining_balance - dec_amount
        if new_remaining == Decimal("0.00"):
            locked_bill.payment_status = Bill.PaymentStatus.PAID
        else:
            locked_bill.payment_status = Bill.PaymentStatus.PARTIALLY_PAID

        locked_bill.save(update_fields=["payment_status", "updated_at"])

        # Create immutable audit log record
        AuditLog.objects.create(
            actor=user,
            action="post_payment",
            target_type="billing.Payment",
            target_id=payment.pk,
            reason=(
                f"Posted payment OR#{payment.receipt_number} of ₱{payment.amount} "
                f"for bill {locked_bill.bill_number} "
                f"(Account: {locked_bill.account.account_number})."
            ),
            old_snapshot=None,
            new_snapshot={
                "payment_id": payment.pk,
                "bill_id": locked_bill.pk,
                "bill_number": locked_bill.bill_number,
                "account_number": locked_bill.account.account_number,
                "customer_name": locked_bill.account.customer.full_name,
                "amount": str(payment.amount),
                "receipt_number": payment.receipt_number,
                "payment_date": str(payment.payment_date),
                "posting_user": user.username,
                "bill_remaining_balance": str(new_remaining),
                "bill_payment_status": locked_bill.payment_status,
            },
        )

        return payment

    @classmethod
    def get_unpaid_bills_for_account(cls, account: Union[WaterAccount, int]):
        """Query unpaid and partially paid bills for an account, ordered by billing period."""
        acc_id = account.pk if isinstance(account, WaterAccount) else account
        return (
            Bill.objects.filter(
                account_id=acc_id,
                payment_status__in=[Bill.PaymentStatus.UNPAID, Bill.PaymentStatus.PARTIALLY_PAID],
            )
            .select_related("account", "account__customer", "tariff")
            .order_by("billing_period")
        )

    @classmethod
    def get_account_balance(cls, account: Union[WaterAccount, int]) -> Decimal:
        """Derive total outstanding balance across all bills for a water account."""
        if isinstance(account, WaterAccount):
            return account.balance
        acc = WaterAccount.objects.get(pk=account)
        return acc.balance

    @classmethod
    def delete_payment(cls, payment: Payment, user):
        """Block deletion of payment records by ordinary staff."""
        if not is_cashier_or_admin(user) or not user.is_superuser:
            raise PermissionDenied("Ordinary staff cannot delete payments.")
        raise ValidationError("Payment records cannot be deleted.")
