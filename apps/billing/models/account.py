from django.db import models

from .classification import AccountClassification
from .customer import Customer


class WaterAccountQuerySet(models.QuerySet):
    def active(self):
        return self.filter(status=WaterAccount.Status.ACTIVE)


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
            models.Index(fields=["customer"]),
        ]

    @property
    def is_open(self):
        return self.status in (self.Status.ACTIVE, self.Status.PENDING)

    def __str__(self):
        return f"{self.account_number} - {self.customer}"
