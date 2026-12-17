"""Plain-Python query, isolation, and projection logic for reading history."""

from django.urls import reverse

from ..billing_period import is_valid_billing_period
from ..models import MeterReading
from ..permissions import is_supervisor_or_admin


def history_base_queryset():
    return MeterReading.objects.select_related(
        "account", "meter", "route_stop", "route_stop__route", "submitting_user"
    )


def filter_reading_history(
    *,
    user,
    billing_period: str | None = None,
    status: str | None = None,
    reader_id: str | int | None = None,
):
    """Return the isolated MeterReading queryset for ``user``.

    - Plumbers see only readings they submitted; ``reader_id`` is ignored.
    - Supervisors and Administrators see all readings, optionally filtered by ``reader_id``.
    Raises ``ValueError`` for invalid filter values.
    """
    if billing_period is not None and not is_valid_billing_period(billing_period):
        raise ValueError(f"Invalid billing period format '{billing_period}'. Expected YYYY-MM.")

    if status is not None:
        valid_statuses = {choice for choice, _label in MeterReading.Status.choices}
        if status not in valid_statuses:
            raise ValueError(f"Invalid status '{status}'.")

    queryset = history_base_queryset()
    if is_supervisor_or_admin(user):
        if reader_id is not None:
            try:
                parsed_reader_id = int(reader_id)
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid reader_id.") from exc
            queryset = queryset.filter(submitting_user_id=parsed_reader_id)
    else:
        queryset = queryset.filter(submitting_user=user)

    if billing_period is not None:
        queryset = queryset.filter(billing_period=billing_period)
    if status is not None:
        queryset = queryset.filter(status=status)
    return queryset


def get_reading_history_entry(*, user, reading_id: int) -> MeterReading | None:
    """Return one visible MeterReading for ``user``, or None if hidden/missing."""
    try:
        reading = history_base_queryset().get(pk=reading_id)
    except MeterReading.DoesNotExist:
        return None
    if not is_supervisor_or_admin(user) and reading.submitting_user_id != user.id:
        return None
    return reading


def reading_to_dict(reading: MeterReading) -> dict:
    """Build the serializer-ready dict for one reading.

    Image access goes through the permission-checked image endpoint, never a
    raw storage URL.
    """
    has_image = bool(reading.meter_image and reading.meter_image.name)
    return {
        "reading_id": reading.pk,
        "status": reading.status,
        "account_number": reading.account.account_number,
        "meter_serial_number": reading.meter.serial_number,
        "billing_period": reading.billing_period,
        "reading_date": reading.reading_date,
        "current_reading": reading.current_reading,
        "previous_reading": reading.previous_reading,
        "consumption": reading.consumption,
        "is_abnormal": reading.is_abnormal,
        "meter_condition": reading.meter_condition,
        "route_stop_id": reading.route_stop_id,
        "remarks": reading.remarks,
        "rejection_reason": (
            reading.rejection_reason if reading.status == MeterReading.Status.REJECTED else ""
        ),
        "client_submission_id": reading.client_submission_id,
        "is_billable": reading.is_billable,
        "has_image": has_image,
        "image_url": (
            reverse("plumber-reading-image", kwargs={"reading_id": reading.pk})
            if has_image
            else None
        ),
    }
