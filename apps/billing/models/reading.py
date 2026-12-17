import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from ..billing_period import is_valid_billing_period
from ..validators import validate_meter_reading_image
from .account import WaterAccount
from .meter import Meter


def meter_reading_image_upload_path(instance, filename: str) -> str:
    """Generate safe, unguessable storage path ignoring client filename/traversal."""
    ext = os.path.splitext(filename)[1].lower() if filename else ".jpg"
    if ext not in [".jpg", ".jpeg", ".png"]:
        ext = ".jpg"
    unique_name = f"{uuid.uuid4().hex}{ext}"
    return os.path.join("meter_readings", unique_name).replace("\\", "/")


class MeterReadingQuerySet(models.QuerySet):
    def pending(self):
        return self.filter(status=MeterReading.Status.PENDING)

    def approved(self):
        return self.filter(status=MeterReading.Status.APPROVED)

    def held(self):
        return self.filter(status=MeterReading.Status.HELD)

    def rejected(self):
        return self.filter(status=MeterReading.Status.REJECTED)

    def abnormal(self):
        return self.filter(is_abnormal=True)

    def for_period(self, period):
        return self.filter(billing_period=period)

    def for_batch(self, batch):
        return self.filter(batch=batch)


class MeterReading(models.Model):
    """An observed water meter index record for an account and billing period."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        HELD = "held", "Held"
        REJECTED = "rejected", "Rejected"

    class MeterCondition(models.TextChoices):
        NORMAL = "normal", "Normal"
        DAMAGED = "damaged", "Damaged"
        LEAKING = "leaking", "Leaking"
        INACCESSIBLE = "inaccessible", "Inaccessible"
        SUSPECTED_TAMPERING = "suspected_tampering", "Suspected Tampering"
        OTHER = "other", "Other"

    account = models.ForeignKey(
        WaterAccount,
        on_delete=models.PROTECT,
        related_name="readings",
    )
    meter = models.ForeignKey(
        Meter,
        on_delete=models.PROTECT,
        related_name="readings",
    )
    billing_period = models.CharField(
        max_length=7,
        help_text="Billing period in YYYY-MM format.",
    )
    reading_date = models.DateField()
    current_reading = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        help_text="Current meter index value.",
    )
    previous_reading = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        help_text="Snapshot of previous approved reading or initial meter reading.",
    )
    consumption = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        help_text="Calculated usage: current_reading - previous_reading.",
    )
    remarks = models.TextField(blank=True, default="")
    submitting_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="submitted_readings",
        help_text="User who submitted or imported this reading.",
    )
    batch = models.ForeignKey(
        "billing.ReadingImportBatch",
        on_delete=models.PROTECT,
        related_name="readings",
        null=True,
        blank=True,
        help_text="Source import batch if created from CSV import.",
    )
    client_submission_id = models.UUIDField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Client-generated unique submission UUID for idempotency.",
    )
    canonical_payload_hash = models.CharField(
        max_length=64,
        blank=True,
        default="",
        help_text="SHA-256 hash of canonical payload for idempotency conflict detection.",
    )
    meter_image = models.ImageField(
        upload_to=meter_reading_image_upload_path,
        null=True,
        blank=True,
        validators=[validate_meter_reading_image],
        help_text="Optional photograph of the meter display taken during reading.",
    )
    is_abnormal = models.BooleanField(
        default=False,
        help_text="Flagged if consumption exceeds configurable threshold.",
    )
    meter_condition = models.CharField(
        max_length=20,
        choices=MeterCondition.choices,
        default=MeterCondition.NORMAL,
        help_text="Observational meter condition; does not affect billing.",
    )
    route_stop = models.ForeignKey(
        "billing.RouteStop",
        on_delete=models.PROTECT,
        related_name="readings",
        null=True,
        blank=True,
        help_text="Assigned route stop for API submissions; null for imports/history.",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reviewed_readings",
        null=True,
        blank=True,
        help_text="Supervisor who dispositioned the reading.",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(
        blank=True,
        default="",
        help_text="Reason for rejection (populated only when status is rejected).",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = MeterReadingQuerySet.as_manager()

    class Meta:
        db_table = "meter_reading"
        ordering = ["-reading_date", "account"]
        verbose_name = "Meter Reading"
        verbose_name_plural = "Meter Readings"
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["account", "billing_period"]),
            models.Index(
                fields=["account", "meter", "status", "-reading_date", "-billing_period"],
                name="reading_prior_approved_idx",
            ),
            models.Index(fields=["submitting_user", "-reading_date"]),
            models.Index(fields=["billing_period", "status"]),
            models.Index(fields=["is_abnormal", "billing_period"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "billing_period"],
                condition=~models.Q(status="rejected"),
                name="unique_reading_per_account_period",
            ),
            models.UniqueConstraint(
                fields=["submitting_user", "client_submission_id"],
                condition=models.Q(client_submission_id__isnull=False),
                name="unique_user_client_submission_id",
            ),
            models.CheckConstraint(
                condition=models.Q(current_reading__gte=0),
                name="meter_reading_current_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(consumption__gte=0),
                name="meter_reading_consumption_non_negative",
            ),
        ]

    def __str__(self):
        return (
            f"{self.account.account_number} ({self.billing_period}): "
            f"{self.current_reading} m³ [{self.status}]"
        )

    @property
    def is_billable(self) -> bool:
        """Only Approved readings can become billable."""
        return self.status == self.Status.APPROVED

    def clean(self):
        super().clean()

        # Validate billing_period format YYYY-MM
        if self.billing_period and not is_valid_billing_period(self.billing_period):
            raise ValidationError({"billing_period": "Billing period must be in YYYY-MM format."})

        # Validate current reading non-negative
        if self.current_reading is not None and self.current_reading < 0:
            raise ValidationError({"current_reading": "Current reading cannot be negative."})

        # Validate consumption non-negative
        if self.consumption is not None and self.consumption < 0:
            raise ValidationError({"consumption": "Consumption cannot be negative."})

        # Validate meter belongs to account
        if self.meter_id and self.account_id:
            if self.meter.account_id != self.account_id:
                raise ValidationError({"meter": "Meter does not belong to the specified account."})

        # Validate route stop consistency when linked (observational link only)
        if self.route_stop_id:
            if (
                self.route_stop.account_id != self.account_id
                or self.route_stop.meter_id != self.meter_id
            ):
                raise ValidationError(
                    {"route_stop": "Route stop does not match the reading account/meter."}
                )

        # Rejection requires a reason
        if self.status == self.Status.REJECTED:
            if not self.rejection_reason or not self.rejection_reason.strip():
                raise ValidationError(
                    {"rejection_reason": "A reason is required when rejecting a reading."}
                )

        # If existing record, protect immutable imported fields and state machine
        if self.pk:
            orig = (
                MeterReading.objects.filter(pk=self.pk)
                .values(
                    "account_id",
                    "meter_id",
                    "billing_period",
                    "reading_date",
                    "current_reading",
                    "previous_reading",
                    "consumption",
                    "submitting_user_id",
                    "batch_id",
                    "client_submission_id",
                    "canonical_payload_hash",
                    "meter_image",
                    "meter_condition",
                    "route_stop_id",
                    "status",
                )
                .first()
            )
            if orig:
                current_img = self.meter_image.name if self.meter_image else ""
                orig_img = orig.get("meter_image") or ""
                # Disallow modifying original imported values
                if (
                    self.account_id != orig["account_id"]
                    or self.meter_id != orig["meter_id"]
                    or self.billing_period != orig["billing_period"]
                    or self.reading_date != orig["reading_date"]
                    or self.current_reading != orig["current_reading"]
                    or self.previous_reading != orig["previous_reading"]
                    or self.consumption != orig["consumption"]
                    or self.submitting_user_id != orig["submitting_user_id"]
                    or self.batch_id != orig["batch_id"]
                    or self.client_submission_id != orig["client_submission_id"]
                    or self.canonical_payload_hash != orig["canonical_payload_hash"]
                    or current_img != orig_img
                    or self.meter_condition != orig["meter_condition"]
                    or self.route_stop_id != orig["route_stop_id"]
                ):
                    raise ValidationError("Original imported reading values cannot be modified.")

                # Disallow state transitions from terminal states
                if orig["status"] == self.Status.REJECTED and self.status != self.Status.REJECTED:
                    raise ValidationError("Rejected readings cannot transition to another status.")
                if orig["status"] == self.Status.APPROVED and self.status != self.Status.APPROVED:
                    raise ValidationError("Approved readings cannot transition to another status.")

    _STATUS_ONLY_UPDATE_FIELDS = frozenset(
        {"status", "reviewed_by", "reviewed_at", "rejection_reason", "updated_at"}
    )

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if not (
            self.pk
            and update_fields
            and set(update_fields).issubset(self._STATUS_ONLY_UPDATE_FIELDS)
        ):
            self.full_clean()
        super().save(*args, **kwargs)
