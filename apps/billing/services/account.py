from django.db import transaction

from ..models import AccountClassification, Customer, WaterAccount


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
        account.save(update_fields=["status", "updated_at"])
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
