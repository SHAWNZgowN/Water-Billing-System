"""Meter Reader route worklist API for Issue #46.

Read-only worklist containing only the authenticated Plumber's active
Route Assignments with ordered active Route Stops, progress totals, and
per-stop current-period reading state. Administrators may inspect any
assignment for support; Plumber isolation is enforced at the queryset
level (foreign assignments are 404, never leaked).
"""

from django.db.models import Prefetch
from django.urls import reverse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.authentication import JWTAuthentication

from ..models import MeterReading, RouteAssignment, RouteStop
from ..models.route import BILLING_PERIOD_RE
from ..permissions import IsPlumberOrAdministrator, is_admin
from ..schema import FORBIDDEN, NOT_FOUND, UNAUTHORIZED, VALIDATION_ERROR
from ..serializers.worklist import WorklistAssignmentSerializer


def _error(detail):
    return Response({"detail": detail}, status=status.HTTP_400_BAD_REQUEST)


def _active_stops_prefetch():
    return Prefetch(
        "route__stops",
        queryset=RouteStop.objects.filter(is_active=True)
        .select_related("account__customer", "account__classification", "meter", "route")
        .order_by("sequence"),
        to_attr="active_ordered_stops",
    )


def _build_entries(assignments):
    """Build serializer-ready worklist entries with bulk reading fetches.

    Uses one query per billing period for current readings plus one query
    per billing period for previous approved readings — never per-stop
    queries.
    """
    assignments = list(assignments)
    if not assignments:
        return []

    by_period = {}
    for assignment in assignments:
        by_period.setdefault(assignment.billing_period, []).append(assignment)

    current_by_account_period = {}
    for period, grouped in by_period.items():
        account_ids = set()
        for assignment in grouped:
            for stop in getattr(assignment.route, "active_ordered_stops", []):
                account_ids.add(stop.account_id)
        if not account_ids:
            continue
        readings = MeterReading.objects.filter(
            account_id__in=account_ids, billing_period=period
        ).select_related("account", "meter")
        for reading in readings:
            current_by_account_period[(reading.account_id, period)] = reading

    prev_by_account_meter_period = {}
    for period, grouped in by_period.items():
        period_account_ids = set()
        for assignment in grouped:
            for stop in getattr(assignment.route, "active_ordered_stops", []):
                period_account_ids.add(stop.account_id)
        if not period_account_ids:
            prev_by_account_meter_period[period] = {}
            continue
        approved = MeterReading.objects.filter(
            account_id__in=period_account_ids,
            status=MeterReading.Status.APPROVED,
            billing_period__lt=period,
        ).order_by("reading_date", "billing_period")
        per_period = {}
        for reading in approved:
            per_period[(reading.account_id, reading.meter_id)] = reading
        prev_by_account_meter_period[period] = per_period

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
                previous = prev.current_reading if prev else stop.meter.initial_reading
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
                    "is_writable": account.status == "active" and meter.is_active,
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


def _filtered_assignments(request):
    """Return the isolated assignment queryset for the caller.

    - Plumbers see only their own active assignments (``reader_id`` and
      ``status`` filters are ignored).
    - Administrators see active assignments by default, optionally
      filtered by ``reader_id``, ``billing_period``, and ``status``.
    Returns (queryset, error_response).
    """
    period = request.query_params.get("billing_period")
    if period is not None and not BILLING_PERIOD_RE.match(period):
        return None, _error(f"Invalid billing period format '{period}'. Expected YYYY-MM.")

    requested_status = request.query_params.get("status")
    if requested_status is not None:
        valid_statuses = {choice for choice, _label in RouteAssignment.Status.choices}
        if requested_status not in valid_statuses:
            return None, _error(f"Invalid status '{requested_status}'.")

    base = (
        RouteAssignment.objects.select_related("route", "reader")
        .prefetch_related(_active_stops_prefetch())
        .order_by("-billing_period", "route__name")
    )
    if is_admin(request.user):
        reader_id = request.query_params.get("reader_id")
        if reader_id is not None:
            try:
                reader_id = int(reader_id)
            except (TypeError, ValueError):
                return None, _error("Invalid reader_id.")
            base = base.filter(reader_id=reader_id)
        if period is not None:
            base = base.filter(billing_period=period)
        if requested_status is not None:
            base = base.filter(status=requested_status)
        else:
            base = base.filter(status=RouteAssignment.Status.ACTIVE)
        return base, None
    base = base.filter(reader=request.user, status=RouteAssignment.Status.ACTIVE)
    if period is not None:
        base = base.filter(billing_period=period)
    return base, None


@extend_schema(
    operation_id="plumber_worklist_list",
    parameters=[
        OpenApiParameter(
            "billing_period",
            str,
            description="Filter by Billing Period in YYYY-MM format.",
        ),
        OpenApiParameter(
            "status",
            str,
            description=(
                "Filter by Route Assignment status. Administrators only; "
                "Meter Readers always receive active assignments."
            ),
        ),
        OpenApiParameter(
            "reader_id",
            int,
            description="Filter by Meter Reader user ID. Administrators only.",
        ),
    ],
    responses={
        200: WorklistAssignmentSerializer(many=True),
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
    },
    description=(
        "List the caller's active Route Assignments with ordered active Route "
        "Stops, progress totals, and current-period reading state. Meter Readers "
        "see only their own assignments."
    ),
)
@api_view(["GET"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsPlumberOrAdministrator])
def plumber_worklist_view(request):
    """List the caller's active route assignments with ordered stops."""
    queryset, error = _filtered_assignments(request)
    if error is not None:
        return error
    entries = _build_entries(queryset)
    return Response(WorklistAssignmentSerializer(entries, many=True).data)


@extend_schema(
    operation_id="plumber_worklist_detail",
    parameters=[
        OpenApiParameter(
            "billing_period",
            str,
            description="Optional YYYY-MM guard; a mismatch returns 404.",
        ),
    ],
    responses={
        200: WorklistAssignmentSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
    description=(
        "Retrieve one Route Assignment worklist. Foreign assignments and "
        "inactive assignments are 404 for Meter Readers."
    ),
)
@api_view(["GET"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsPlumberOrAdministrator])
def plumber_worklist_detail_view(request, assignment_id):
    """Retrieve a single assignment worklist; foreign assignments are 404."""
    period = request.query_params.get("billing_period")
    if period is not None and not BILLING_PERIOD_RE.match(period):
        return _error(f"Invalid billing period format '{period}'. Expected YYYY-MM.")

    try:
        assignment = (
            RouteAssignment.objects.select_related("route", "reader")
            .prefetch_related(_active_stops_prefetch())
            .get(pk=assignment_id)
        )
    except RouteAssignment.DoesNotExist:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)

    if not is_admin(request.user):
        if assignment.reader_id != request.user.id:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        if assignment.status != RouteAssignment.Status.ACTIVE:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
    if period is not None and assignment.billing_period != period:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)

    (entry,) = _build_entries([assignment])
    return Response(WorklistAssignmentSerializer(entry).data)
