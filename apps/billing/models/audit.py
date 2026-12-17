from django.conf import settings
from django.db import models


class AuditLogQuerySet(models.QuerySet):
    def delete(self):
        raise ValueError("AuditLog records cannot be deleted.")

    def update(self, **kwargs):
        raise ValueError("AuditLog records are immutable and cannot be updated.")


class AuditLogManager(models.Manager):
    def get_queryset(self):
        return AuditLogQuerySet(self.model, using=self._db)


class AuditLog(models.Model):
    """Immutable audit trail for business events.

    Records are append-only: deleting or updating existing entries
    is blocked at the model layer.
    """

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="audit_logs",
        help_text="Staff user who performed the action.",
    )
    action = models.CharField(
        max_length=100,
        help_text='Short verb phrase, e.g. "created_reading", "approved_reading".',
    )
    target_type = models.CharField(
        max_length=100,
        help_text='Model label of the affected object, e.g. "billing.MeterReading".',
    )
    target_id = models.PositiveBigIntegerField(
        help_text="Primary key of the affected object.",
    )
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    reason = models.TextField(
        blank=True,
        default="",
        help_text="Optional explanation or comment for the action.",
    )
    old_snapshot = models.JSONField(
        blank=True,
        null=True,
        help_text="JSON snapshot of the object before the action.",
    )
    new_snapshot = models.JSONField(
        blank=True,
        null=True,
        help_text="JSON snapshot of the object after the action.",
    )

    objects = AuditLogManager()

    class Meta:
        db_table = "audit_log"
        ordering = ["-timestamp"]
        verbose_name = "Audit Log"
        verbose_name_plural = "Audit Logs"
        indexes = [
            models.Index(fields=["target_type", "target_id", "-timestamp"]),
            models.Index(fields=["actor", "-timestamp"]),
            models.Index(fields=["action", "-timestamp"]),
        ]

    def __str__(self):
        return f"{self.actor} {self.action} {self.target_type}#{self.target_id}"

    def save(self, *args, **kwargs):
        """Allow only initial creation, block updates."""
        if self.pk:
            raise ValueError("AuditLog records are immutable and cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Block deletion of audit records."""
        raise ValueError("AuditLog records cannot be deleted.")
