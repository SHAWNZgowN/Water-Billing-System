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

    @staticmethod
    def search_accounts(query: str, limit: int = 50):
        """Locate accounts by account number, customer name, meter serial, or address."""
        if not query or not str(query).strip():
            return WaterAccount.objects.none()
        clean_q = str(query).strip()
        from django.db.models import Q

        qs = (
            WaterAccount.objects.select_related("customer", "classification")
            .with_balances()
            .filter(
                Q(account_number__icontains=clean_q)
                | Q(customer__first_name__icontains=clean_q)
                | Q(customer__last_name__icontains=clean_q)
                | Q(customer__organization_name__icontains=clean_q)
                | Q(meters__serial_number__icontains=clean_q)
                | Q(address__icontains=clean_q)
            )
            .distinct()
            .order_by("account_number")
        )
        return qs[:limit] if limit is not None else qs

    @staticmethod
    def get_account_history_data(account_or_pk) -> dict:
        """Fetch unified customer inquiry history data efficiently without N+1 queries."""
        from ..models import Bill, Meter, MeterReading, Payment

        if isinstance(account_or_pk, WaterAccount):
            account_id = account_or_pk.pk
        else:
            account_id = account_or_pk

        account = (
            WaterAccount.objects.select_related("customer", "classification")
            .with_balances()
            .get(pk=account_id)
        )

        meters = list(
            Meter.objects.filter(account=account).order_by("-is_active", "-installation_date")
        )
        active_meter = next((m for m in meters if m.is_active), None)

        readings = list(
            MeterReading.objects.filter(account=account)
            .select_related("meter", "reviewed_by", "submitting_user")
            .order_by("-reading_date", "-created_at")
        )

        bills = list(
            Bill.objects.filter(account=account)
            .select_related("tariff", "issuing_user", "reading")
            .with_balance()
            .order_by("-billing_period")
        )

        payments = list(
            Payment.objects.filter(bill__account=account)
            .select_related("bill", "posting_user")
            .order_by("-payment_date", "-created_at")
        )

        unpaid_bills = [
            b
            for b in bills
            if b.payment_status in (Bill.PaymentStatus.UNPAID, Bill.PaymentStatus.PARTIALLY_PAID)
        ]

        return {
            "account": account,
            "customer": account.customer,
            "classification": account.classification,
            "meters": meters,
            "active_meter": active_meter,
            "readings": readings,
            "bills": bills,
            "unpaid_bills": unpaid_bills,
            "payments": payments,
            "derived_balance": {
                "total_billed": account.total_billed,
                "total_paid": account.total_paid,
                "balance": account.balance,
                "unpaid_bills_count": len(unpaid_bills),
            },
        }
