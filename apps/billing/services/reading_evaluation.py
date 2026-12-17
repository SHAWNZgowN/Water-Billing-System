"""Unified Reading Evaluation module.

Single owner of:
- Active Water Account and Meter eligibility checks
- Active (non-rejected) account-period duplicate detection
- Single and bulk prior-approved-reading baseline lookup (strictly billing_period < target)
- Consumption calculation and abnormal-threshold flagging

Used consistently by mobile submission, CSV import preview/confirmation, and worklists.
"""

from collections.abc import Iterable
from decimal import Decimal
from typing import Optional

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import OuterRef, Subquery

from ..models import Meter, MeterReading, WaterAccount


def get_abnormal_threshold() -> Decimal:
    """Return the configured abnormal consumption threshold in cubic meters."""
    return Decimal(str(getattr(settings, "ABNORMAL_CONSUMPTION_THRESHOLD", 50.0)))


def evaluate_account_meter_eligibility(
    account: WaterAccount,
    meter: Meter,
) -> dict[str, str]:
    """Validate that an account and meter are active and paired.

    Returns a field-keyed dict of error messages (empty when eligible).
    """
    errors: dict[str, str] = {}
    if account.status != WaterAccount.Status.ACTIVE:
        errors["account_number"] = (
            f"Account '{account.account_number}' is {account.status} and cannot accept readings."
        )
    if meter.account_id != account.id:
        errors["meter_serial_number"] = (
            f"Meter '{meter.serial_number}' does not belong to account '{account.account_number}'."
        )
    elif not meter.is_active:
        errors["meter_serial_number"] = f"Meter '{meter.serial_number}' is inactive."
    return errors


def has_active_reading_for_period(account: WaterAccount, billing_period: str) -> bool:
    """Return True if a non-rejected MeterReading already exists for account and period."""
    return (
        MeterReading.objects.filter(account=account, billing_period=billing_period)
        .exclude(status=MeterReading.Status.REJECTED)
        .exists()
    )


def previous_approved_reading_for(
    account_id: int,
    meter_id: int,
    target_period: str,
    initial_reading: Decimal,
) -> Decimal:
    """Return latest approved reading strictly before target_period, else initial_reading."""
    prev_approved = (
        MeterReading.objects.filter(
            account_id=account_id,
            meter_id=meter_id,
            status=MeterReading.Status.APPROVED,
            billing_period__lt=target_period,
        )
        .order_by("-reading_date", "-billing_period", "-pk")
        .values_list("current_reading", flat=True)
        .first()
    )
    return prev_approved if prev_approved is not None else initial_reading


def bulk_previous_approved_readings(
    account_ids: Iterable[int],
    target_period: str,
    meter_ids: Optional[Iterable[int]] = None,
) -> dict[tuple[int, int], Decimal]:
    """Bulk-fetch latest approved reading strictly before target_period per meter.

    Returns ``{(account_id, meter_id): current_reading}`` in a single bounded
    database query rather than loading all historical readings into Python.
    """
    ids = set(account_ids)
    if not ids:
        return {}
    meters = Meter.objects.filter(account_id__in=ids)
    if meter_ids is not None:
        m_ids = set(meter_ids)
        if not m_ids:
            return {}
        meters = meters.filter(pk__in=m_ids)
    latest_prior = (
        MeterReading.objects.filter(
            account_id=OuterRef("account_id"),
            meter_id=OuterRef("pk"),
            status=MeterReading.Status.APPROVED,
            billing_period__lt=target_period,
        )
        .order_by("-reading_date", "-billing_period", "-pk")
        .values("current_reading")[:1]
    )
    rows = meters.annotate(_prev_reading=Subquery(latest_prior)).values_list(
        "account_id", "pk", "_prev_reading"
    )
    return {
        (account_id, meter_id): prev for account_id, meter_id, prev in rows if prev is not None
    }


def evaluate_consumption(
    current_reading: Decimal,
    previous_reading: Decimal,
    abnormal_threshold: Optional[Decimal] = None,
) -> tuple[Decimal, bool]:
    """Compute consumption and abnormal flag, raising ValidationError if negative."""
    consumption = current_reading - previous_reading
    if consumption < Decimal("0.000"):
        raise ValidationError(
            {
                "current_reading": (
                    f"Current reading ({current_reading}) cannot be less than "
                    f"previous reading ({previous_reading})."
                )
            }
        )
    threshold = abnormal_threshold if abnormal_threshold is not None else get_abnormal_threshold()
    return consumption, consumption > threshold
