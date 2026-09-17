from django.db import models


class AccountClassificationQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)


class AccountClassification(models.Model):
    """Category that classifies a water account (e.g. Residential, Commercial)."""

    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)
    description = models.TextField(blank=True)

    objects = AccountClassificationQuerySet.as_manager()

    class Meta:
        db_table = "account_classification"
        ordering = ["name"]
        verbose_name = "Account Classification"
        verbose_name_plural = "Account Classifications"
        indexes = [
            models.Index(fields=["is_active"]),
        ]

    def __str__(self):
        return self.name
