from datetime import date
from typing import Optional

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import AccountClassification, Customer, Meter, WaterAccount


class MeterService:
    """Service layer for meter lifecycle and business rules."""

    @staticmethod
    def validate_one_active_meter(account: WaterAccount, exclude_pk: Optional[int] = None) -> None:
        """Validate that an account has at most one active meter."""
        qs = Meter.objects.filter(account=account, is_active=True)
        if exclude_pk is not None:
            qs = qs.exclude(pk=exclude_pk)
        if qs.exists():
            raise ValidationError(
                'This account already has an active meter. '
                'Retire the existing meter before activating another.'
            )

    @classmethod
    @transaction.atomic
    def install_meter(
        cls,
        account: WaterAccount,
        serial_number: str,
        size: str,
        installation_date: date,
        initial_reading: float = 0,
    ) -> Meter:
        """Install a new active meter on a water account."""
        cls.validate_one_active_meter(account)
        meter = Meter(
            account=account,
            serial_number=serial_number,
            size=size,
            installation_date=installation_date,
            initial_reading=initial_reading,
            is_active=True,
        )
        meter.full_clean()
        meter.save()
        return meter

    @staticmethod
    @transaction.atomic
    def retire_meter(
        meter: Meter,
        retired_at: Optional[date] = None,
        reason: str = '',
    ) -> Meter:
        """Retire an active meter."""
        retirement_date = retired_at or date.today()
        meter.is_active = False
        meter.retired_at = retirement_date
        meter.retirement_reason = reason
        meter.full_clean()
        meter.save()
        return meter


class WaterAccountService:
    """Service layer for water account lifecycle and state transitions."""

    @staticmethod
    @transaction.atomic
    def create_account(
        account_number: str,
        customer: Customer,
        classification: AccountClassification,
        address: str,
        barangay: str,
        status: str = WaterAccount.Status.PENDING,
    ) -> WaterAccount:
        """Create a water account for a customer."""
        account = WaterAccount(
            account_number=account_number,
            customer=customer,
            classification=classification,
            address=address,
            barangay=barangay,
            status=status,
        )
        account.full_clean()
        account.save()
        return account

    @staticmethod
    @transaction.atomic
    def update_status(account: WaterAccount, new_status: str) -> WaterAccount:
        """Transition account lifecycle status."""
        account.status = new_status
        account.full_clean()
        account.save(update_fields=['status', 'updated_at'])
        return account

    @classmethod
    def activate(cls, account: WaterAccount) -> WaterAccount:
        return cls.update_status(account, WaterAccount.Status.ACTIVE)

    @classmethod
    def disconnect(cls, account: WaterAccount) -> WaterAccount:
        return cls.update_status(account, WaterAccount.Status.DISCONNECTED)

    @classmethod
    def close(cls, account: WaterAccount) -> WaterAccount:
        return cls.update_status(account, WaterAccount.Status.CLOSED)


class CustomerService:
    """Service layer for customer record management."""

    @staticmethod
    @transaction.atomic
    def create_customer(
        first_name: str = '',
        last_name: str = '',
        organization_name: str = '',
        middle_name: str = '',
        phone: str = '',
        email: str = '',
        address: str = '',
        notes: str = '',
    ) -> Customer:
        """Create a customer record."""
        customer = Customer(
            first_name=first_name,
            last_name=last_name,
            organization_name=organization_name,
            middle_name=middle_name,
            phone=phone,
            email=email,
            address=address,
            notes=notes,
        )
        customer.full_clean()
        customer.save()
        return customer
