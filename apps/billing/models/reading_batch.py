from django.conf import settings
from django.db import models


class ReadingImportBatchQuerySet(models.QuerySet):
    def previewed(self):
        return self.filter(status=ReadingImportBatch.Status.PREVIEWED)

    def confirmed(self):
        return self.filter(status=ReadingImportBatch.Status.CONFIRMED)

    def failed(self):
        return self.filter(status=ReadingImportBatch.Status.FAILED)


class ReadingImportBatch(models.Model):
    """Submitted CSV package containing offline meter readings."""

    class Status(models.TextChoices):
        PREVIEWED = "previewed", "Previewed"
        CONFIRMED = "confirmed", "Confirmed"
        FAILED = "failed", "Failed"

    file = models.FileField(
        upload_to="reading_imports/%Y/%m/",
        help_text="Original uploaded CSV file.",
    )
    original_filename = models.CharField(
        max_length=255,
        help_text="Original name of the uploaded CSV file.",
    )
    uploader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reading_import_batches",
        help_text="Supervisor or staff who uploaded the batch.",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PREVIEWED,
        db_index=True,
    )
    total_rows = models.PositiveIntegerField(default=0)
    valid_rows_count = models.PositiveIntegerField(default=0)
    error_rows_count = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True, default="")

    objects = ReadingImportBatchQuerySet.as_manager()

    class Meta:
        db_table = "reading_import_batch"
        ordering = ["-uploaded_at"]
        verbose_name = "Reading Import Batch"
        verbose_name_plural = "Reading Import Batches"
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["uploader", "-uploaded_at"]),
        ]

    def __str__(self):
        return (
            f"Batch #{self.pk or 'new'}: {self.original_filename} "
            f"({self.status}, {self.valid_rows_count}/{self.total_rows} valid)"
        )

    @property
    def is_previewed(self):
        return self.status == self.Status.PREVIEWED

    @property
    def is_confirmed(self):
        return self.status == self.Status.CONFIRMED


class ReadingImportRowQuerySet(models.QuerySet):
    def valid(self):
        return self.filter(status=ReadingImportRow.Status.VALID)

    def invalid(self):
        return self.filter(status=ReadingImportRow.Status.INVALID)


class ReadingImportRow(models.Model):
    """Input row from a reading import batch preserving raw values and validation status."""

    class Status(models.TextChoices):
        VALID = "valid", "Valid"
        INVALID = "invalid", "Invalid"

    batch = models.ForeignKey(
        ReadingImportBatch,
        on_delete=models.CASCADE,
        related_name="rows",
    )
    row_number = models.PositiveIntegerField(
        help_text="1-based row index in the CSV file (excluding header).",
    )
    raw_data = models.JSONField(
        default=dict,
        help_text="Raw values captured from the CSV row.",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.VALID,
        db_index=True,
    )
    error_message = models.TextField(
        blank=True,
        default="",
        help_text="Validation failure message if invalid.",
    )

    # Parsed values for preview and confirmation
    account_number = models.CharField(max_length=50, blank=True, default="")
    meter_serial_number = models.CharField(max_length=50, blank=True, default="")
    billing_period = models.CharField(max_length=20, blank=True, default="")
    reading_date = models.DateField(null=True, blank=True)
    current_reading = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        null=True,
        blank=True,
    )
    previous_reading = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        null=True,
        blank=True,
    )
    consumption = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        null=True,
        blank=True,
    )
    is_abnormal = models.BooleanField(default=False)
    remarks = models.TextField(blank=True, default="")

    objects = ReadingImportRowQuerySet.as_manager()

    class Meta:
        db_table = "reading_import_row"
        ordering = ["row_number"]
        verbose_name = "Reading Import Row"
        verbose_name_plural = "Reading Import Rows"
        indexes = [
            models.Index(fields=["batch", "status"]),
            models.Index(fields=["batch", "row_number"]),
        ]

    def __str__(self):
        return f"Batch #{self.batch_id} Row #{self.row_number} ({self.status})"
