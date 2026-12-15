"""Per-row domain validation for CSV reading imports.

Decoding, header normalization, and row extraction live in
:mod:`apps.billing.imports.reading_csv`. Import orchestration, transaction
boundaries, and confirmation live in
:mod:`apps.billing.services.reading_import`.
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

from django.core.exceptions import ValidationError

from ..billing_period import is_valid_billing_period
from ..models import (
    Meter,
    ReadingImportBatch,
    ReadingImportRow,
    WaterAccount,
)
from ..services.reading_evaluation import (
    evaluate_account_meter_eligibility,
    evaluate_consumption,
    has_active_reading_for_period,
    previous_approved_reading_for,
)
from ..validators import today_pht
from .reading_csv import REQUIRED_HEADERS

# ReadingImportRow field length limits (validated before persistence).
MAX_ACCOUNT_NUMBER_LEN = 50
MAX_METER_SERIAL_LEN = 50
MAX_BILLING_PERIOD_LEN = 20
MAX_DECIMAL_PLACES = 3

# ReadingImportRow.current_reading is DecimalField(max_digits=10, decimal_places=3).
# Overshooting it writes a row SQLite accepts but cannot convert back, so every
# later read of that row raises decimal.InvalidOperation.
MAX_CURRENT_READING = Decimal("9999999.999")

REQUIRED_FIELD_ERRORS = (
    ("account_number", "Account number is required."),
    ("meter_serial_number", "Meter serial number is required."),
    ("billing_period", "Billing period is required."),
    ("reading_date", "Reading date is required."),
    ("current_reading", "Current reading is required."),
)


REQUIRED_VALUE_KEYS = frozenset(REQUIRED_HEADERS) | {"remarks"}


def _require_value_keys(values: dict[str, str]) -> None:
    missing = REQUIRED_VALUE_KEYS - values.keys()
    if missing:
        raise ValidationError(
            f"Extracted CSV row is missing required fields: {', '.join(sorted(missing))}."
        )


def validate_field_formats(
    values: dict[str, str],
) -> tuple[list[str], Optional[date], Optional[Decimal]]:
    """Return ``(errors, reading_date, current_reading)`` for one extracted row.

    ``values`` keys are the canonical names from ``REQUIRED_HEADERS`` plus
    ``remarks`` (see :func:`extract_row`); missing keys read as empty.
    """
    errors = [message for field, message in REQUIRED_FIELD_ERRORS if not values.get(field, "")]

    account_number = values.get("account_number", "")
    if len(account_number) > MAX_ACCOUNT_NUMBER_LEN:
        errors.append(
            f"Account number exceeds maximum length of {MAX_ACCOUNT_NUMBER_LEN} characters."
        )

    meter_serial = values.get("meter_serial_number", "")
    if len(meter_serial) > MAX_METER_SERIAL_LEN:
        errors.append(
            f"Meter serial number exceeds maximum length of {MAX_METER_SERIAL_LEN} characters."
        )

    period = values.get("billing_period", "")
    if len(period) > MAX_BILLING_PERIOD_LEN:
        errors.append(
            f"Billing period exceeds maximum length of {MAX_BILLING_PERIOD_LEN} characters."
        )
    elif period and not is_valid_billing_period(period):
        errors.append(f"Invalid billing period format '{period}'. Expected YYYY-MM.")

    parsed_date = None
    if values.get("reading_date", ""):
        try:
            parsed_date = datetime.strptime(values.get("reading_date", ""), "%Y-%m-%d").date()
            if parsed_date > today_pht():
                errors.append("Reading date cannot be in the future.")
        except ValueError:
            errors.append(
                f"Invalid reading date '{values.get('reading_date', '')}'. Expected YYYY-MM-DD."
            )

    parsed_current = None
    raw_current = values.get("current_reading", "")
    if raw_current:
        try:
            candidate = Decimal(raw_current)
        except (InvalidOperation, TypeError):
            candidate = None

        if candidate is None:
            errors.append(f"Invalid current reading '{raw_current}'. Must be a valid number.")
        elif not candidate.is_finite():
            errors.append(f"Invalid current reading '{raw_current}'. Must be a finite number.")
        elif candidate < Decimal("0"):
            errors.append("Current reading cannot be negative.")
        elif candidate > MAX_CURRENT_READING:
            errors.append(
                f"Current reading '{raw_current}' exceeds the maximum of {MAX_CURRENT_READING}."
            )
        elif (
            isinstance(candidate.as_tuple().exponent, int)
            and candidate.as_tuple().exponent < -MAX_DECIMAL_PLACES
        ):
            errors.append(
                f"Current reading '{raw_current}' cannot have more than "
                f"{MAX_DECIMAL_PLACES} decimal places."
            )
        else:
            parsed_current = candidate

    return errors, parsed_date, parsed_current


def resolve_account(account_number: str) -> tuple[Optional[WaterAccount], Optional[str]]:
    """Return ``(account, error)`` for the CSV account number."""
    if not account_number:
        return None, None
    try:
        account = WaterAccount.objects.select_related("customer").get(
            account_number=account_number
        )
    except WaterAccount.DoesNotExist:
        return None, f"Account '{account_number}' not found."
    return account, None


def resolve_meter(
    meter_serial_number: str, account: Optional[WaterAccount]
) -> tuple[Optional[Meter], list[str]]:
    """Return ``(meter, errors)`` for the CSV meter serial number."""
    if not meter_serial_number:
        return None, []
    try:
        meter = Meter.objects.select_related("account").get(serial_number=meter_serial_number)
    except Meter.DoesNotExist:
        return None, [f"Meter '{meter_serial_number}' not found."]

    errors = []
    if account is not None:
        eligibility = evaluate_account_meter_eligibility(account, meter)
        errors.extend(eligibility.values())
    elif not meter.is_active:
        errors.append(f"Meter '{meter_serial_number}' is inactive.")
    return meter, errors


def previous_reading_for(account: WaterAccount, meter: Meter, billing_period: str) -> Decimal:
    """Latest approved reading strictly before billing_period, else the meter's initial reading."""
    return previous_approved_reading_for(
        account.id, meter.id, billing_period, meter.initial_reading
    )


def build_import_row(
    *,
    batch: ReadingImportBatch,
    row_number: int,
    raw_data: dict[str, str],
    values: dict[str, str],
    seen_account_periods: set[tuple[str, str]],
    abnormal_threshold: Decimal,
) -> ReadingImportRow:
    """Validate one extracted CSV row and build its unsaved ``ReadingImportRow``.

    :param values: canonical names from ``REQUIRED_HEADERS`` plus ``remarks``
        (see :func:`extract_row`); missing keys raise ``ValidationError``.
    ``seen_account_periods`` is updated in place so the caller can detect
    account/period duplicates across the file. The returned row carries the
    diagnostics: ``Status.VALID`` with an empty ``error_message``, or
    ``Status.INVALID`` with every failure joined into ``error_message``.
    """
    _require_value_keys(values)
    account_number = values.get("account_number", "")
    meter_serial_number = values.get("meter_serial_number", "")
    period = values.get("billing_period", "")

    errors, parsed_date, parsed_current = validate_field_formats(values)

    if account_number and period:
        pair = (account_number, period)
        if pair in seen_account_periods:
            errors.append(
                f"Duplicate reading for account '{account_number}' and period "
                f"'{period}' in import file."
            )
        else:
            seen_account_periods.add(pair)

    account, account_error = resolve_account(account_number)
    meter, meter_errors = resolve_meter(meter_serial_number, account)
    if account_error:
        errors.append(account_error)
    elif account is not None and meter is None and account.status != WaterAccount.Status.ACTIVE:
        errors.append(
            f"Account '{account.account_number}' is {account.status} and cannot accept readings."
        )
    errors.extend(meter_errors)

    if account and period and has_active_reading_for_period(account, period):
        errors.append(
            f"Reading for account '{account_number}' and period '{period}' already exists."
        )

    previous_reading = None
    consumption = None
    is_abnormal = False
    if account and meter and parsed_current is not None and not errors:
        previous_reading = previous_reading_for(account, meter, period)
        try:
            consumption, is_abnormal = evaluate_consumption(
                parsed_current, previous_reading, abnormal_threshold=abnormal_threshold
            )
        except ValidationError:
            consumption = parsed_current - previous_reading
            errors.append(
                f"Negative consumption detected: current reading ({parsed_current}) "
                f"is less than previous reading ({previous_reading})."
            )

    status = ReadingImportRow.Status.INVALID if errors else ReadingImportRow.Status.VALID
    return ReadingImportRow(
        batch=batch,
        row_number=row_number,
        raw_data=raw_data,
        status=status,
        error_message="; ".join(errors),
        account_number=account_number[:MAX_ACCOUNT_NUMBER_LEN],
        meter_serial_number=meter_serial_number[:MAX_METER_SERIAL_LEN],
        billing_period=period[:MAX_BILLING_PERIOD_LEN],
        reading_date=parsed_date,
        current_reading=parsed_current,
        previous_reading=previous_reading,
        consumption=consumption,
        is_abnormal=is_abnormal,
        remarks=values.get("remarks", ""),
    )
