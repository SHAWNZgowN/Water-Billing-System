from decimal import Decimal

from django.db import models

from .classification import AccountClassification
from .customer import Customer


class WaterAccountQuerySet(models.QuerySet):
    def active(self):
        return self.filter(status=WaterAccount.Status.ACTIVE)

    def with_balances(self):
        from django.db.models import (
            Count,
            DecimalField,
            ExpressionWrapper,
            F,
            IntegerField,
            OuterRef,
            Subquery,
            Sum,
            Value,
        )
        from django.db.models.functions import Coalesce

        from .bill import Bill
        from .payment import Payment

        billed_subquery = (
            Bill.objects.filter(account=OuterRef("pk"))
            .values("account")
            .annotate(total=Sum("amount"))
            .values("total")
        )
        paid_subquery = (
            Payment.objects.filter(bill__account=OuterRef("pk"))
            .values("bill__account")
            .annotate(total=Sum("amount"))
            .values("total")
        )
        unpaid_count_subquery = (
            Bill.objects.filter(
                account=OuterRef("pk"),
                payment_status__in=[
                    Bill.PaymentStatus.UNPAID,
                    Bill.PaymentStatus.PARTIALLY_PAID,
                ],
            )
            .values("account")
            .annotate(cnt=Count("pk"))
            .values("cnt")
        )
        return self.annotate(
            _total_billed=Coalesce(
                Subquery(
                    billed_subquery,
                    output_field=DecimalField(max_digits=12, decimal_places=2),
                ),
                Value(Decimal("0.00"), output_field=DecimalField(max_digits=12, decimal_places=2)),
            ),
            _total_paid=Coalesce(
                Subquery(
                    paid_subquery,
                    output_field=DecimalField(max_digits=12, decimal_places=2),
                ),
                Value(Decimal("0.00"), output_field=DecimalField(max_digits=12, decimal_places=2)),
            ),
            _unpaid_bills_count=Coalesce(
                Subquery(unpaid_count_subquery, output_field=IntegerField()),
                Value(0, output_field=IntegerField()),
            ),
        ).annotate(
            _balance=ExpressionWrapper(
                F("_total_billed") - F("_total_paid"),
                output_field=DecimalField(max_digits=12, decimal_places=2),
            )
        )

    def with_outstanding_balance(self):
        """Return accounts that have a net outstanding balance greater than zero."""
        return self.with_balances().filter(_balance__gt=0)

    def with_outstanding_bills(self):
        """Return accounts that have unpaid or partially paid bills."""
        from .bill import Bill

        return (
            self.with_balances()
            .filter(
                bills__payment_status__in=[
                    Bill.PaymentStatus.UNPAID,
                    Bill.PaymentStatus.PARTIALLY_PAID,
                ]
            )
            .distinct()
        )


class WaterAccount(models.Model):
    """A billable water service account linked to a customer."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        PENDING = "pending", "Pending"
        DISCONNECTED = "disconnected", "Disconnected"
        CLOSED = "closed", "Closed"

    account_number = models.CharField(
        max_length=20,
        unique=True,
        help_text="Externally meaningful account number",
    )
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="accounts",
    )
    classification = models.ForeignKey(
        AccountClassification,
        on_delete=models.PROTECT,
        related_name="accounts",
    )
    address = models.TextField()
    barangay = models.CharField(max_length=100)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = WaterAccountQuerySet.as_manager()

    class Meta:
        db_table = "water_account"
        ordering = ["account_number"]
        verbose_name = "Water Account"
        verbose_name_plural = "Water Accounts"
        indexes = [
            models.Index(fields=["status"]),
        ]

    @property
    def is_open(self):
        return self.status in (self.Status.ACTIVE, self.Status.PENDING)

    @property
    def total_billed(self) -> Decimal:
        if hasattr(self, "_total_billed"):
            return self._total_billed
        res = self.bills.aggregate(total=models.Sum("amount"))["total"]
        return res if res is not None else Decimal("0.00")

    @property
    def total_paid(self) -> Decimal:
        if hasattr(self, "_total_paid"):
            return self._total_paid
        from .payment import Payment

        res = Payment.objects.filter(bill__account=self).aggregate(total=models.Sum("amount"))[
            "total"
        ]
        return res if res is not None else Decimal("0.00")

    @property
    def balance(self) -> Decimal:
        if hasattr(self, "_balance"):
            return self._balance
        return self.total_billed - self.total_paid

    @property
    def unpaid_bills_count(self) -> int:
        if hasattr(self, "_unpaid_bills_count"):
            return self._unpaid_bills_count
        return self.get_unpaid_bills().count()

    def get_unpaid_bills(self):
        """Return unpaid or partially paid bills for this account ordered by billing period."""
        from .bill import Bill

        return (
            self.bills.filter(
                payment_status__in=[Bill.PaymentStatus.UNPAID, Bill.PaymentStatus.PARTIALLY_PAID]
            )
            .with_balance()
            .order_by("billing_period")
        )

    def __str__(self):
        return f"{self.account_number} - {self.customer}"
