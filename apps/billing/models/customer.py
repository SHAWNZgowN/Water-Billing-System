from django.core.exceptions import ValidationError
from django.db import models


class CustomerQuerySet(models.QuerySet):
    pass  # extend with domain-specific filters as needed


class Customer(models.Model):
    """Standalone customer data record — not tied to a Django auth User."""

    first_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100, blank=True)
    organization_name = models.CharField(
        max_length=200,
        blank=True,
        help_text='Organization, business, or entity name if applicable.',
    )
    middle_name = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = CustomerQuerySet.as_manager()

    class Meta:
        db_table = 'customer'
        ordering = ['last_name', 'first_name']
        verbose_name = 'Customer'
        verbose_name_plural = 'Customers'
        indexes = [
            models.Index(fields=['last_name', 'first_name']),
            models.Index(fields=['organization_name']),
        ]

    def clean(self):
        if not self.last_name and not self.organization_name:
            raise ValidationError(
                'Customer must have either a last name or an organization name.'
            )

    @property
    def full_name(self):
        person_name = f'{self.first_name} {self.last_name}'.strip()
        if self.organization_name and person_name:
            return f'{self.organization_name} ({person_name})'
        if self.organization_name:
            return self.organization_name
        return person_name

    def __str__(self):
        return self.full_name
