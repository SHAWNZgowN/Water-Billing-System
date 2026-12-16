from dataclasses import dataclass, field
from typing import Optional

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction

from ..models import AuditLog, Bill, MeterReading
from ..permissions import is_billing_clerk_or_admin
from .tariff import TariffService


@dataclass
class BillGenerationResult:
    billing_period: str
    created_count: int
    skipped_count: int
    bills: list[Bill] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class BillingService:
    """Service layer for tariff-driven bill generation and lifecycle."""

    @classmethod
    def check_billing_permission(cls, user):
        if not is_billing_clerk_or_admin(user):
            raise PermissionDenied("Only billing clerks or administrators can generate bills.")

    @classmethod
    @transaction.atomic
    def generate_bills_for_period(
        cls,
        billing_period: str,
        user,
        account_ids: Optional[list[int]] = None,
        check_permission: bool = True,
    ) -> BillGenerationResult:
        """Generate one reproducible Bill per approved account-period.

        Atomic and idempotent. Excludes Pending, Held, and Rejected readings.
        """
        if check_permission:
            cls.check_billing_permission(user)

        TariffService.parse_billing_period(billing_period)

        readings_qs = (
            MeterReading.objects.select_for_update()
            .filter(
                billing_period=billing_period,
                status=MeterReading.Status.APPROVED,
            )
            .select_related("account", "account__classification", "account__customer", "meter")
            .order_by("account__account_number")
        )
        if account_ids is not None:
            readings_qs = readings_qs.filter(account_id__in=account_ids)

        # Existing bills for this period for idempotency
        existing_account_ids = set(
            Bill.objects.filter(billing_period=billing_period).values_list("account_id", flat=True)
        )

        tariff_cache: dict[int, tuple] = {}
        bills_to_create: list[Bill] = []
        skipped_count = 0

        for reading in readings_qs:
            account = reading.account
            if account.pk in existing_account_ids:
                skipped_count += 1
                continue

            # Resolve and cache tariff + ordered brackets per classification
            cls_id = account.classification_id
            if cls_id not in tariff_cache:
                tariff = TariffService.get_tariff_for_period(
                    account.classification, billing_period
                )
                tariff_cache[cls_id] = (tariff, tariff._get_ordered_brackets())
            tariff, brackets = tariff_cache[cls_id]

            # Calculate consumption strictly from current minus previous reading snapshot
            consumption = reading.current_reading - reading.previous_reading
            if consumption < 0:
                raise ValidationError(
                    f"Account {account.account_number} has negative consumption: {consumption} m³."
                )

            calc_result = tariff.calculate_charges(consumption, brackets=brackets)

            bill_number = f"BIL-{billing_period.replace('-', '')}-{account.account_number}"

            bills_to_create.append(
                Bill(
                    bill_number=bill_number,
                    account=account,
                    reading=reading,
                    tariff=tariff,
                    billing_period=billing_period,
                    current_reading=reading.current_reading,
                    previous_reading=reading.previous_reading,
                    consumption=consumption,
                    amount=calc_result["total_amount"],
                    tariff_snapshot=calc_result["snapshot"],
                    issuing_user=user,
                    payment_status=Bill.PaymentStatus.UNPAID,
                )
            )
            existing_account_ids.add(account.pk)

        created_bills: list[Bill] = []
        if bills_to_create:
            try:
                with transaction.atomic():
                    created_bills = Bill.objects.bulk_create(bills_to_create)
            except IntegrityError as exc:
                raise ValidationError(
                    f"Concurrent bill generation conflict for period '{billing_period}'. "
                    "Please retry."
                ) from exc

            AuditLog.objects.bulk_create(
                [
                    AuditLog(
                        actor=user,
                        action="generate_bill",
                        target_type="billing.Bill",
                        target_id=bill.pk,
                        reason=(
                            f"Generated bill for account {bill.account.account_number} "
                            f"for period {billing_period}."
                        ),
                        old_snapshot=None,
                        new_snapshot={
                            "bill_number": bill.bill_number,
                            "account_number": bill.account.account_number,
                            "billing_period": billing_period,
                            "consumption": str(bill.consumption),
                            "amount": str(bill.amount),
                            "tariff_id": bill.tariff_id,
                            "tariff_name": bill.tariff.name,
                            "issuing_user": user.username,
                        },
                    )
                    for bill in created_bills
                ]
            )

        return BillGenerationResult(
            billing_period=billing_period,
            created_count=len(created_bills),
            skipped_count=skipped_count,
            bills=created_bills,
        )

    @classmethod
    @transaction.atomic
    def generate_bill_for_reading(
        cls,
        reading: MeterReading,
        user,
        check_permission: bool = True,
    ) -> Bill:
        """Generate bill for an individual approved reading."""
        if check_permission:
            cls.check_billing_permission(user)

        if reading.status != MeterReading.Status.APPROVED:
            raise ValidationError(
                f"Reading #{reading.pk} is {reading.get_status_display()}. "
                "Only Approved readings are eligible for billing."
            )

        existing_bill = Bill.objects.filter(
            account=reading.account,
            billing_period=reading.billing_period,
        ).first()
        if existing_bill:
            return existing_bill

        res = cls.generate_bills_for_period(
            billing_period=reading.billing_period,
            user=user,
            account_ids=[reading.account_id],
            check_permission=False,
        )
        if res.bills:
            return res.bills[0]
        return Bill.objects.get(account=reading.account, billing_period=reading.billing_period)
