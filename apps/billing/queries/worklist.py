"""Plain-Python query, isolation, and projection logic for Plumber worklists."""

from django.db.models import Prefetch
from django.urls import reverse

from ..billing_period import is_valid_billing_period
from ..models import MeterReading, RouteAssignment, RouteStop
from ..permissions import is_admin
from ..services.reading_evaluation import bulk_previous_approved_readings


def active_stops_prefetch() -> Prefetch:
    return Prefetch(
        "route__stops",
        queryset=RouteStop.objects.filter(is_active=True)
        .select_related("account__customer", "account__classification", "meter", "route")
        .order_by("sequence"),
        to_attr="active_ordered_stops",
    )


def filter_worklist_assignments(
    *,
    user,
    billing_period: str | None = None,
    status: str | None = None,
    reader_id: str | int | None = None,
):
    """Return the isolated RouteAssignment queryset for ``user``.

    Raises ``ValueError`` for invalid filter values.
    """
    if billing_period is not None and not is_valid_billing_period(billing_period):
        raise ValueError(f"Invalid billing period format '{billing_period}'. Expected YYYY-MM.")

    if status is not None:
        valid_statuses = {choice for choice, _label in RouteAssignment.Status.choices}
        if status not in valid_statuses:
            raise ValueError(f"Invalid status '{status}'.")

    queryset = (
        RouteAssignment.objects.select_related("route", "reader")
        .prefetch_related(active_stops_prefetch())
        .order_by("-billing_period", "route__name")
    )
    if is_admin(user):
        if reader_id is not None:
            try:
                parsed_reader_id = int(reader_id)
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid reader_id.") from exc
            queryset = queryset.filter(reader_id=parsed_reader_id)
        if billing_period is not None:
            queryset = queryset.filter(billing_period=billing_period)
        if status is not None:
            queryset = queryset.filter(status=status)
        else:
            queryset = queryset.filter(status=RouteAssignment.Status.ACTIVE)
        return queryset

    queryset = queryset.filter(reader=user, status=RouteAssignment.Status.ACTIVE)
    if billing_period is not None:
        queryset = queryset.filter(billing_period=billing_period)
    return queryset


def get_worklist_assignment(
    *,
    user,
    assignment_id: int,
    billing_period: str | None = None,
) -> RouteAssignment | None:
    """Return one visible RouteAssignment for ``user``, or None if hidden/missing.

    Raises ``ValueError`` for an invalid ``billing_period`` format.
    """
    if billing_period is not None and not is_valid_billing_period(billing_period):
        raise ValueError(f"Invalid billing period format '{billing_period}'. Expected YYYY-MM.")

    try:
        assignment = (
            RouteAssignment.objects.select_related("route", "reader")
            .prefetch_related(active_stops_prefetch())
            .get(pk=assignment_id)
        )
    except RouteAssignment.DoesNotExist:
        return None

    if not is_admin(user):
        if assignment.reader_id != user.id:
            return None
        if assignment.status != RouteAssignment.Status.ACTIVE:
            return None
    if billing_period is not None and assignment.billing_period != billing_period:
        return None
    return assignment


def build_worklist_entries(assignments) -> list[dict]:
    """Build serializer-ready worklist entries with bounded bulk reading fetches.

    Uses one query per billing period for current-period readings plus one
    bounded subquery per billing period for latest prior approved readings.
    """
    assignments = list(assignments)
    if not assignments:
        return []

    by_period: dict[str, list[RouteAssignment]] = {}
    for assignment in assignments:
        by_period.setdefault(assignment.billing_period, []).append(assignment)

    current_by_account_period: dict[tuple[int, str], MeterReading] = {}
    prev_by_account_meter_period: dict[str, dict[tuple[int, int], object]] = {}

    for period, grouped in by_period.items():
        account_ids: set[int] = set()
        meter_ids: set[int] = set()
        for assignment in grouped:
            for stop in getattr(assignment.route, "active_ordered_stops", []):
                account_ids.add(stop.account_id)
                meter_ids.add(stop.meter_id)
        if not account_ids:
            prev_by_account_meter_period[period] = {}
            continue

        readings = (
            MeterReading.objects.filter(account_id__in=account_ids, billing_period=period)
            .select_related("account", "meter")
            .order_by("created_at", "pk")
        )
        for reading in readings:
            key = (reading.account_id, period)
            existing = current_by_account_period.get(key)
            if existing is None or existing.status == MeterReading.Status.REJECTED:
                current_by_account_period[key] = reading

        prev_by_account_meter_period[period] = bulk_previous_approved_readings(
            account_ids, period, meter_ids=meter_ids
        )

    entries = []
    for assignment in assignments:
        stops = getattr(assignment.route, "active_ordered_stops", [])
        stop_dicts = []
        completed = 0
        for stop in stops:
            current = current_by_account_period.get((stop.account_id, assignment.billing_period))
            if current is not None:
                completed += 1
                reading_state = current.status
                previous = current.previous_reading
                reading_id = current.pk
                current_reading = current.current_reading
                consumption = current.consumption
                is_abnormal = current.is_abnormal
                meter_condition = current.meter_condition
                has_image = bool(current.meter_image and current.meter_image.name)
                image_url = (
                    reverse("plumber-reading-image", kwargs={"reading_id": current.pk})
                    if has_image
                    else None
                )
            else:
                reading_state = "not_started"
                prev = prev_by_account_meter_period.get(assignment.billing_period, {}).get(
                    (stop.account_id, stop.meter_id)
                )
                previous = prev if prev is not None else stop.meter.initial_reading
                reading_id = None
                current_reading = None
                consumption = None
                is_abnormal = False
                meter_condition = None
                has_image = False
                image_url = None
            account = stop.account
            meter = stop.meter
            stop_dicts.append(
                {
                    "route_stop_id": stop.pk,
                    "sequence": stop.sequence,
                    "account_number": account.account_number,
                    "customer_name": account.customer.full_name,
                    "address": account.address,
                    "barangay": account.barangay,
                    "account_status": account.status,
                    "meter_serial_number": meter.serial_number,
                    "meter_initial_reading": meter.initial_reading,
                    "meter_is_active": meter.is_active,
                    "is_writable": (
                        account.status == "active"
                        and meter.is_active
                        and (current is None or current.status == MeterReading.Status.REJECTED)
                    ),
                    "previous_reading": previous,
                    "reading_state": reading_state,
                    "reading_id": reading_id,
                    "current_reading": current_reading,
                    "consumption": consumption,
                    "is_abnormal": is_abnormal,
                    "meter_condition": meter_condition,
                    "has_image": has_image,
                    "image_url": image_url,
                }
            )
        total = len(stop_dicts)
        entries.append(
            {
                "assignment_id": assignment.pk,
                "route_id": assignment.route_id,
                "route_name": assignment.route.name,
                "route_code": assignment.route.code,
                "billing_period": assignment.billing_period,
                "status": assignment.status,
                "total_stops": total,
                "completed_stops": completed,
                "remaining_stops": total - completed,
                "stops": stop_dicts,
            }
        )
    return entries
