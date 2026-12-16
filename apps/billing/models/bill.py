import re
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import DecimalField, ExpressionWrapper, F, Sum, Value
from django.db.models.functions import Coalesce

from .account import WaterAccount
from .reading import MeterReading
from .tariff import Tariff


class BillQuerySet(models.QuerySet):
    def for_period(self, period: str):
        return self.filter(billing_period=period)

    def for_classification(self, classification):
        if hasattr(classification, "pk"):
            return self.filter(account__classification=classification)
        if isinstance(classification, int) or (
            isinstance(classification, str) and classification.isdigit()
        ):
            return self.filter(account__classification_id=classification)
        return self.filter(account__classification__name__iexact=str(classification))

    def for_account(self, account):
        return self.filter(account=account)

    def unpaid(self):
        return self.filter(payment_status=Bill.PaymentStatus.UNPAID)

    def partially_paid(self):
        return self.filter(payment_status=Bill.PaymentStatus.PARTIALLY_PAID)

    def paid(self):
        return self.filter(payment_status=Bill.PaymentStatus.PAID)

    def outstanding(self):
        return self.filter(
            payment_status__in=[Bill.PaymentStatus.UNPAID, Bill.PaymentStatus.PARTIALLY_PAID]
        )

    def with_balance(self):
        return self.annotate(
            _total_paid=Coalesce(
                Sum("payments__amount"),
                Value(Decimal("0.00"), output_field=DecimalField()),
            )
        ).annotate(
            _remaining_balance=ExpressionWrapper(
                F("amount") - F("_total_paid"),
                output_field=DecimalField(),
            )
        )


class Bill(models.Model):
    """An issued water utility charge record generated from an approved meter reading."""

    class PaymentStatus(models.TextChoices):
        UNPAID = "unpaid", "Unpaid"
        PARTIALLY_PAID = "partially_paid", "Partially Paid"
        PAID = "paid", "Paid"

    bill_number = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
        help_text="Unique human-readable bill invoice identifier.",
    )
    account = models.ForeignKey(
        WaterAccount,
        on_delete=models.PROTECT,
        related_name="bills",
    )
    reading = models.OneToOneField(
        MeterReading,
        on_delete=models.PROTECT,
        related_name="bill",
        help_text="Approved meter reading this bill was generated from.",
    )
    tariff = models.ForeignKey(
        Tariff,
        on_delete=models.PROTECT,
        related_name="bills",
        help_text="Tariff version used at calculation time.",
    )
    billing_period = models.CharField(
        max_length=7,
        db_index=True,
        help_text="Billing period in YYYY-MM format.",
    )
    current_reading = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        help_text="Current meter index at billing time.",
    )
    previous_reading = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        help_text="Previous meter index snapshot.",
    )
    consumption = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        help_text="Billed consumption volume in cubic meters.",
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Total bill amount due in PHP.",
    )
    tariff_snapshot = models.JSONField(
        help_text="Snapshot of tariff rates and calculation breakdown at issue time.",
    )
    issuing_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issued_bills",
        help_text="Staff user who generated the bill.",
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.UNPAID,
        db_index=True,
    )
    issue_date = models.DateField(auto_now_add=True)
    due_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = BillQuerySet.as_manager()

    class Meta:
        db_table = "bill"
        ordering = ["-billing_period", "account__account_number"]
        verbose_name = "Bill"
        verbose_name_plural = "Bills"
        indexes = [
            models.Index(fields=["billing_period"]),
            models.Index(fields=["account", "billing_period"]),
            models.Index(fields=["payment_status"]),
            models.Index(fields=["-created_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "billing_period"],
                name="unique_bill_per_account_period",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gte=0),
                name="bill_amount_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(consumption__gte=0),
                name="bill_consumption_non_negative",
            ),
        ]

    def __str__(self):
        acc = self.account.account_number
        return f"{self.bill_number} - {acc} ({self.billing_period}): ₱{self.amount}"

    def clean(self):
        super().clean()

        if self.billing_period and not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", self.billing_period):
            raise ValidationError({"billing_period": "Billing period must be in YYYY-MM format."})

        if self.reading_id and self.reading.status != MeterReading.Status.APPROVED:
            raise ValidationError(
                {"reading": "Only Approved meter readings can be used to generate bills."}
            )

        if self.account_id and self.reading_id and self.reading.account_id != self.account_id:
            raise ValidationError({"reading": "Reading account does not match bill account."})

        if (
            self.billing_period
            and self.reading_id
            and self.reading.billing_period != self.billing_period
        ):
            raise ValidationError(
                {"billing_period": "Billing period does not match reading period."}
            )

        if self.pk:
            orig = (
                Bill.objects.filter(pk=self.pk)
                .values(
                    "account_id",
                    "reading_id",
                    "tariff_id",
                    "billing_period",
                    "current_reading",
                    "previous_reading",
                    "consumption",
                    "amount",
                    "tariff_snapshot",
                    "issuing_user_id",
                )
                .first()
            )
            if orig:
                if (
                    self.account_id != orig["account_id"]
                    or self.reading_id != orig["reading_id"]
                    or self.tariff_id != orig["tariff_id"]
                    or self.billing_period != orig["billing_period"]
                    or self.current_reading != orig["current_reading"]
                    or self.previous_reading != orig["previous_reading"]
                    or self.consumption != orig["consumption"]
                    or self.amount != orig["amount"]
                    or self.tariff_snapshot != orig["tariff_snapshot"]
                    or self.issuing_user_id != orig["issuing_user_id"]
                ):
                    raise ValidationError(
                        "Generated bills are immutable. Core financial fields cannot be modified."
                    )

    @property
    def total_paid(self) -> Decimal:
        if hasattr(self, "_total_paid"):
            return self._total_paid
        res = self.payments.aggregate(total=models.Sum("amount"))["total"]
        return res if res is not None else Decimal("0.00")

    @property
    def balance(self) -> Decimal:
        if hasattr(self, "_remaining_balance"):
            return self._remaining_balance
        return max(Decimal("0.00"), self.amount - self.total_paid)

    @property
    def remaining_balance(self) -> Decimal:
        return self.balance

    def delete(self, *args, **kwargs):
        if self.payments.exists():
            raise ValidationError("Cannot delete a bill that has associated payments.")
        super().delete(*args, **kwargs)

    _STATUS_ONLY_UPDATE_FIELDS = frozenset({"payment_status", "updated_at"})

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if not (
            self.pk
            and update_fields
            and set(update_fields).issubset(self._STATUS_ONLY_UPDATE_FIELDS)
        ):
            self.full_clean()
        super().save(*args, **kwargs)
