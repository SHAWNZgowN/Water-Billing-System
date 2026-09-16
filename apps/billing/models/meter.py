from datetime import date

from django.core.exceptions import ValidationError
from django.db import models

from .account import WaterAccount


class MeterQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)


class Meter(models.Model):
    """Physical water meter installed on a WaterAccount."""

    serial_number = models.CharField(max_length=50, unique=True)
    account = models.ForeignKey(
        WaterAccount,
        on_delete=models.PROTECT,
        related_name='meters',
    )
    size = models.CharField(max_length=20, help_text='Pipe size, e.g. 1/2 inch')
    installation_date = models.DateField()
    initial_reading = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        default=0,
    )
    is_active = models.BooleanField(default=True)
    retired_at = models.DateField(null=True, blank=True)
    retirement_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = MeterQuerySet.as_manager()

    class Meta:
        db_table = 'meter'
        ordering = ['serial_number']
        verbose_name = 'Meter'
        verbose_name_plural = 'Meters'
        indexes = [
            models.Index(fields=['account', 'is_active']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['account'],
                condition=models.Q(is_active=True),
                name='unique_active_meter_per_account',
            ),
        ]

    def __str__(self):
        return f'Meter {self.serial_number} ({self.account})'

    @classmethod
    def validate_one_active_meter(cls, account, exclude_pk=None):
        """Raise ValidationError if account already has an active meter."""
        qs = cls.objects.filter(account=account, is_active=True)
        if exclude_pk is not None:
            qs = qs.exclude(pk=exclude_pk)
        if qs.exists():
            raise ValidationError(
                'This account already has an active meter. '
                'Retire the existing meter before activating another.'
            )

    def clean(self):
        # Installation date in the future
        if self.installation_date and self.installation_date > date.today():
            raise ValidationError(
                {'installation_date': 'Installation date cannot be in the future.'}
            )

        # Negative initial reading
        if self.initial_reading is not None and self.initial_reading < 0:
            raise ValidationError(
                {'initial_reading': 'Initial reading cannot be negative.'}
            )

        # Retired but still marked active
        if self.retired_at and self.is_active:
            raise ValidationError('A retired meter cannot be active.')

        # Inactive without a retirement date — gracefully set today
        if not self.is_active and not self.retired_at:
            self.retired_at = date.today()

        # Retirement date before installation date
        if self.installation_date and self.retired_at:
            if self.retired_at < self.installation_date:
                raise ValidationError(
                    {'retired_at': 'Retirement date cannot be before installation date.'}
                )

        # One active meter per account
        if self.is_active and self.account_id:
            self.validate_one_active_meter(self.account, exclude_pk=self.pk)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
