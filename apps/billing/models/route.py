import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from .account import WaterAccount
from .meter import Meter

BILLING_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class RouteQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)


class Route(models.Model):
    """Staff-managed field-work route grouping water accounts for meter reading."""

    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(
        max_length=20, unique=True, help_text="Stable short route code, e.g. R-001."
    )
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = RouteQuerySet.as_manager()

    class Meta:
        db_table = "route"
        ordering = ["name"]
        verbose_name = "Route"
        verbose_name_plural = "Routes"
        indexes = [
            models.Index(fields=["is_active"]),
        ]

    def __str__(self):
        return self.name

    def _generate_code(self):
        base = re.sub(r"[^A-Z0-9]+", "-", (self.name or "").upper()).strip("-")[:20]
        if not base:
            base = "R"
        candidate = base[:20]
        suffix = 2
        while Route.objects.filter(code=candidate).exclude(pk=self.pk).exists():
            tail = f"-{suffix}"
            candidate = f"{base[: 20 - len(tail)]}{tail}"
            suffix += 1
        return candidate

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = self._generate_code()
        self.full_clean()
        super().save(*args, **kwargs)


class RouteStopQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)

    def for_route(self, route):
        return self.filter(route=route).order_by("sequence")


class RouteStop(models.Model):
    """Ordered stop on a route identifying one water account and its installed meter."""

    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="stops")
    account = models.ForeignKey(WaterAccount, on_delete=models.PROTECT, related_name="route_stops")
    meter = models.ForeignKey(Meter, on_delete=models.PROTECT, related_name="route_stops")
    sequence = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        help_text="Deterministic visit order within the route.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = RouteStopQuerySet.as_manager()

    class Meta:
        db_table = "route_stop"
        ordering = ["route", "sequence"]
        verbose_name = "Route Stop"
        verbose_name_plural = "Route Stops"
        indexes = [
            models.Index(fields=["route", "sequence"]),
            models.Index(fields=["account"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["route", "account"], name="unique_route_account_stop"),
            models.UniqueConstraint(fields=["route", "sequence"], name="unique_route_sequence"),
        ]

    def __str__(self):
        return f"{self.route.name} #{self.sequence} - {self.account.account_number}"

    def clean(self):
        super().clean()
        if self.meter_id and self.account_id:
            if self.meter.account_id != self.account_id:
                raise ValidationError({"meter": "Meter does not belong to the specified account."})
        if self.meter_id and not self.meter.is_active:
            raise ValidationError({"meter": "Meter is inactive."})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class RouteAssignmentQuerySet(models.QuerySet):
    def active(self):
        return self.filter(status=RouteAssignment.Status.ACTIVE)

    def for_period(self, period):
        return self.filter(billing_period=period)

    def for_reader(self, reader):
        return self.filter(reader=reader)


class RouteAssignment(models.Model):
    """Billing-period assignment of a route to a meter reader (Plumber)."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    route = models.ForeignKey(Route, on_delete=models.PROTECT, related_name="assignments")
    reader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="route_assignments",
        help_text="Plumber user assigned to read this route.",
    )
    billing_period = models.CharField(max_length=7, help_text="Billing period in YYYY-MM format.")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.ACTIVE, db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = RouteAssignmentQuerySet.as_manager()

    class Meta:
        db_table = "route_assignment"
        ordering = ["-billing_period", "route__name"]
        verbose_name = "Route Assignment"
        verbose_name_plural = "Route Assignments"
        indexes = [
            models.Index(fields=["billing_period"]),
            models.Index(fields=["reader", "billing_period"]),
            models.Index(fields=["status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["route", "billing_period"],
                name="unique_route_assignment_per_period",
            ),
        ]

    def __str__(self):
        return f"{self.route.name} ({self.billing_period}): {self.reader}"

    def clean(self):
        super().clean()
        if self.billing_period and not BILLING_PERIOD_RE.match(self.billing_period):
            raise ValidationError({"billing_period": "Billing period must be in YYYY-MM format."})
        if self.reader_id:
            from ..permissions import is_plumber

            if not is_plumber(self.reader):
                raise ValidationError({"reader": "Assigned reader must have the Plumber role."})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
