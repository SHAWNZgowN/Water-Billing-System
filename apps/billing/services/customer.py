from django.db import transaction

from ..models import Customer


class CustomerService:
    """Service layer for customer record management."""

    @staticmethod
    @transaction.atomic
    def create_customer(
        first_name: str = "",
        last_name: str = "",
        organization_name: str = "",
        middle_name: str = "",
        phone: str = "",
        email: str = "",
        address: str = "",
        notes: str = "",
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
