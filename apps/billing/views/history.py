"""Meter Reader reading-history API for Issue #48.

Read-only view of a Meter Reader's own submitted readings with optional
billing-period and review-status filters, plus a detail view exposing Route
Stop identity, account/meter identity, reading values, Meter Condition,
review status, rejection reason, idempotency identity, billability, and a
permission-checked image reference.

Isolation is enforced at the queryset/API boundary: non-administrators only
ever see readings they submitted (foreign IDs are 404, never leaked).
Administrators may inspect any reading for support. No batch synchronization
endpoint is introduced: offline safety stays on the existing individual
idempotent submission contract.
"""

from django.urls import reverse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.authentication import JWTAuthentication

from ..models import MeterReading
from ..models.route import BILLING_PERIOD_RE
from ..permissions import IsPlumberOrAdministrator, is_admin
from ..schema import (
    CONFLICT,
    FORBIDDEN,
    NOT_FOUND,
    SUBMISSION_VALIDATION_ERROR,
    THROTTLED,
    UNAUTHORIZED,
    VALIDATION_ERROR,
)
from ..serializers import (
    PlumberReadingResponseSerializer,
    PlumberReadingSubmissionSerializer,
    ReadingHistorySerializer,
)
from ..throttling import PlumberUnsafeMethodThrottle
from .plumber import process_plumber_submission


def _error(detail):
    return Response({"detail": detail}, status=status.HTTP_400_BAD_REQUEST)


def _not_found():
    return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)


def _base_queryset():
    return MeterReading.objects.select_related(
        "account", "meter", "route_stop", "route_stop__route", "submitting_user"
    )


def _reading_to_dict(reading):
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
        "rejection_reason": reading.rejection_reason,
        "client_submission_id": reading.client_submission_id,
        "is_billable": reading.is_billable,
        "has_image": has_image,
        "image_url": (
            reverse("plumber-reading-image", kwargs={"reading_id": reading.pk})
            if has_image
            else None
        ),
    }


def _filtered_history(request):
    """Return the isolated reading queryset for the caller.

    - Plumbers see only readings they submitted; ``reader_id`` is ignored.
    - Administrators see all readings, optionally filtered by ``reader_id``.
    - Both may filter by ``billing_period`` (YYYY-MM) and ``status``.
    Returns (queryset, error_response).
    """
    period = request.query_params.get("billing_period")
    if period is not None and not BILLING_PERIOD_RE.match(period):
        return None, _error(f"Invalid billing period format '{period}'. Expected YYYY-MM.")

    review_status = request.query_params.get("status")
    if review_status is not None:
        valid_statuses = {choice for choice, _label in MeterReading.Status.choices}
        if review_status not in valid_statuses:
            return None, _error(f"Invalid status '{review_status}'.")

    queryset = _base_queryset()
    if is_admin(request.user):
        reader_id = request.query_params.get("reader_id")
        if reader_id is not None:
            try:
                reader_id = int(reader_id)
            except (TypeError, ValueError):
                return None, _error("Invalid reader_id.")
            queryset = queryset.filter(submitting_user_id=reader_id)
    else:
        queryset = queryset.filter(submitting_user=request.user)
    if period is not None:
        queryset = queryset.filter(billing_period=period)
    if review_status is not None:
        queryset = queryset.filter(status=review_status)
    return queryset, None


def _history_list_response(request):
    queryset, error = _filtered_history(request)
    if error is not None:
        return error
    entries = [_reading_to_dict(reading) for reading in queryset]
    return Response(ReadingHistorySerializer(entries, many=True).data)


@extend_schema(
    methods=["GET"],
    operation_id="plumber_readings_list",
    parameters=[
        OpenApiParameter(
            "billing_period",
            str,
            description="Filter by Billing Period in YYYY-MM format.",
        ),
        OpenApiParameter(
            "status",
            str,
            description="Filter by Reading Review Status (pending, held, approved, rejected).",
        ),
        OpenApiParameter(
            "reader_id",
            int,
            description="Filter by submitting user ID. Administrators only.",
        ),
    ],
    responses={
        200: ReadingHistorySerializer(many=True),
        400: SUBMISSION_VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
    },
    description=(
        "List the caller's submitted readings with review state, billability, "
        "client submission identity, and a permission-checked image reference. "
        "Meter Readers see only their own readings."
    ),
)
@extend_schema(
    methods=["POST"],
    operation_id="plumber_readings_create",
    request=PlumberReadingSubmissionSerializer,
    responses={
        201: PlumberReadingResponseSerializer,
        200: PlumberReadingResponseSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        409: CONFLICT,
        429: THROTTLED,
    },
    description=(
        "Submission alias for ``/api/v1/plumber/submission/``; identical "
        "validation, idempotent replay, and conflict behavior."
    ),
)
@api_view(["GET", "POST"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsPlumberOrAdministrator])
@throttle_classes([PlumberUnsafeMethodThrottle])
def plumber_readings_collection_view(request):
    """Reading history (GET) sharing the path with submission replay (POST).

    GET lists the caller's own submitted readings (all readings for
    administrators). POST delegates to the shared submission handler so the
    ``plumber-readings`` alias stays behavior-identical to
    ``plumber-submission``, including the idempotent offline retry contract.
    """
    if request.method == "POST":
        return process_plumber_submission(request)
    return _history_list_response(request)


@extend_schema(
    operation_id="plumber_readings_detail",
    responses={
        200: ReadingHistorySerializer,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
    description=(
        "Retrieve one submitted reading. Foreign readings are 404 for Meter "
        "Readers; Administrators may inspect any reading."
    ),
)
@api_view(["GET"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsPlumberOrAdministrator])
def plumber_reading_detail_view(request, reading_id):
    """Retrieve one submitted reading; foreign readings are 404."""
    try:
        reading = _base_queryset().get(pk=reading_id)
    except MeterReading.DoesNotExist:
        return _not_found()
    if not is_admin(request.user) and reading.submitting_user_id != request.user.id:
        return _not_found()
    return Response(ReadingHistorySerializer(_reading_to_dict(reading)).data)
