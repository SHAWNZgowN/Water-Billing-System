"""Shared Billing Period (YYYY-MM) validation and parsing utilities."""

import calendar
import re
from datetime import date

from django.core.exceptions import ValidationError

BILLING_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def is_valid_billing_period(billing_period: str) -> bool:
    """Return True iff billing_period is a strict YYYY-MM string."""
    return isinstance(billing_period, str) and bool(BILLING_PERIOD_RE.match(billing_period))


def parse_billing_period(billing_period: str) -> tuple[int, int, date, date]:
    """Validate YYYY-MM format and return (year, month, period_start, period_end)."""
    if not is_valid_billing_period(billing_period):
        raise ValidationError(
            f"Invalid billing period format: '{billing_period}'. Expected YYYY-MM."
        )
    year, month = map(int, billing_period.split("-"))
    _, last_day = calendar.monthrange(year, month)
    return year, month, date(year, month, 1), date(year, month, last_day)
