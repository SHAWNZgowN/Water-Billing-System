from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from .bill import Bill


class PaymentQuerySet(models.QuerySet):
    """Custom QuerySet for Payment model."""

    def for_account(self, account):
        return self.filter(bill__account=account)

    def for_bill(self, bill):
        return self.filter(bill=bill)

    def for_receipt(self, receipt_number: str):
        return self.filter(receipt_number=receipt_number)

    def for_cashier(self, user):
        return self.filter(posting_user=user)

    def for_date(self, date_val):
        return self.filter(payment_date=date_val)

    def total_collected(self) -> Decimal:
        res = self.aggregate(total=models.Sum("amount"))["total"]
        return res if res is not None else Decimal("0.00")

    def delete(self):
        raise ValidationError("Payment records cannot be deleted.")


class Payment(models.Model):
    """An official utility bill payment record posted by a cashier."""

    bill = models.ForeignKey(
        Bill,
        on_delete=models.PROTECT,
        related_name="payments",
        help_text="Bill against which this payment is applied.",
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Payment amount in PHP.",
    )
    payment_date = models.DateField(
        default=date.today,
        help_text="Date the payment was received.",
    )
    receipt_number = models.CharField(
        max_length=50,
        unique=True,
        help_text="Official receipt or reference number.",
    )
    posting_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="posted_payments",
        help_text="Cashier or staff user who posted the payment.",
    )
    remarks = models.TextField(
        blank=True,
        default="",
        help_text="Optional remarks or notes about the payment.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = PaymentQuerySet.as_manager()

    class Meta:
        db_table = "payment"
        ordering = ["-payment_date", "-created_at"]
        verbose_name = "Payment"
        verbose_name_plural = "Payments"
        indexes = [
            models.Index(fields=["bill", "-payment_date"]),
            models.Index(fields=["-payment_date", "-created_at"]),
            models.Index(fields=["posting_user", "-payment_date"]),
            models.Index(fields=["-created_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="payment_amount_positive",
            ),
        ]

    def __str__(self):
        acc = self.bill.account.account_number if self.bill_id else "Unknown"
        return f"OR #{self.receipt_number} - ₱{self.amount} ({acc})"

    @property
    def account(self):
        return self.bill.account

    @property
    def customer(self):
        return self.bill.account.customer

    def clean(self):
        super().clean()

        if self.amount is None or self.amount <= Decimal("0.00"):
            raise ValidationError({"amount": "Payment amount must be greater than zero."})

        if self.receipt_number:
            self.receipt_number = self.receipt_number.strip()
            if not self.receipt_number:
                raise ValidationError({"receipt_number": "Official receipt number is required."})

        if self.bill_id:
            if not self.pk:
                existing_paid = self.bill.payments.aggregate(total=models.Sum("amount"))[
                    "total"
                ] or Decimal("0.00")
                remaining = self.bill.amount - existing_paid
                if self.amount > remaining:
                    raise ValidationError(
                        {
                            "amount": (
                                f"Payment amount ₱{self.amount} exceeds remaining bill "
                                f"balance of ₱{remaining}."
                            )
                        }
                    )
            else:
                orig = (
                    Payment.objects.filter(pk=self.pk)
                    .values(
                        "bill_id",
                        "amount",
                        "receipt_number",
                        "posting_user_id",
                        "payment_date",
                    )
                    .first()
                )
                if orig:
                    if (
                        self.bill_id != orig["bill_id"]
                        or self.amount != orig["amount"]
                        or self.receipt_number != orig["receipt_number"]
                        or self.posting_user_id != orig["posting_user_id"]
                        or self.payment_date != orig["payment_date"]
                    ):
                        raise ValidationError(
                            "Payment records are immutable. "
                            "Core financial fields cannot be modified."
                        )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Payment records cannot be deleted.")
