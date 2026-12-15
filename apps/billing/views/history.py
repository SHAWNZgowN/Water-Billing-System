"""Meter Reader reading-history API.

Read-only view of submitted readings with optional Billing Period and
Reading Review Status filters, plus a detail view exposing Route Stop
identity, account/meter identity, submitted values, Meter Condition, remarks,
review status, rejection reason, client submission identity, billability, and
a permission-checked image reference.

Isolation is enforced at the queryset/API boundary: Meter Readers only ever
see readings they submitted (foreign IDs are 404, never leaked). Supervisors
and Administrators may inspect any reading read-only for support and audit.
No batch synchronization endpoint is introduced: offline safety stays on the
existing individual idempotent submission contract.
"""

from django.urls import reverse
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)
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

from ..billing_period import is_valid_billing_period
from ..models import MeterReading
from ..permissions import IsReadingHistoryReader, is_supervisor_or_admin
from ..schema import (
    CONFLICT,
    FORBIDDEN,
    NOT_FOUND,
    QUERY_VALIDATION_ERROR,
    SUBMISSION_VALIDATION_ERROR,
    THROTTLED,
    UNAUTHORIZED,
)
from ..serializers import (
    PlumberReadingResponseSerializer,
    PlumberReadingSubmissionSerializer,
    ReadingHistorySerializer,
)
from ..throttling import PlumberUnsafeMethodThrottle
from .plumber import (
    SUBMISSION_CREATED_EXAMPLE,
    SUBMISSION_REPLAY_EXAMPLE,
    SUBMISSION_REQUEST_EXAMPLE,
    process_plumber_submission,
)

READING_HISTORY_EXAMPLE = OpenApiExample(
    "Submitted reading with review outcome",
    value={
        "reading_id": 555,
        "status": "pending",
        "account_number": "ACC-2026-001",
        "meter_serial_number": "MTR-2026-001",
        "billing_period": "2026-01",
        "reading_date": "2026-01-15",
        "current_reading": "120.500",
        "previous_reading": "110.000",
        "consumption": "10.500",
        "is_abnormal": False,
        "meter_condition": "normal",
        "route_stop_id": 101,
        "remarks": "Meter clear and readable",
        "rejection_reason": "",
        "client_submission_id": "c8a74e50-2d7c-48c9-bb2e-33671a5ff634",
        "is_billable": False,
        "has_image": True,
        "image_url": "/api/v1/plumber/readings/555/image/",
    },
    response_only=True,
)
READING_DETAIL_EXAMPLE = OpenApiExample(
    "Reading detail with review outcome and image reference",
    value={
        "reading_id": 555,
        "status": "approved",
        "account_number": "ACC-2026-001",
        "meter_serial_number": "MTR-2026-001",
        "billing_period": "2026-01",
        "reading_date": "2026-01-15",
        "current_reading": "120.500",
        "previous_reading": "110.000",
        "consumption": "10.500",
        "is_abnormal": False,
        "meter_condition": "normal",
        "route_stop_id": 101,
        "remarks": "Meter clear and readable",
        "rejection_reason": "",
        "client_submission_id": "c8a74e50-2d7c-48c9-bb2e-33671a5ff634",
        "is_billable": True,
        "has_image": True,
        "image_url": "/api/v1/plumber/readings/555/image/",
    },
    response_only=True,
)
NOT_FOUND_EXAMPLE = OpenApiExample(
    "Reading not visible to the caller",
    value={"detail": "Not found."},
    response_only=True,
)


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


def _filtered_history(request):
    """Return the isolated reading queryset for the caller.

    - Plumbers see only readings they submitted; ``reader_id`` is ignored.
    - Supervisors and Administrators see all readings read-only for support
      and audit, optionally filtered by ``reader_id``.
    - All callers may filter by ``billing_period`` (YYYY-MM) and ``status``.
    Returns (queryset, error_response).
    """
    period = request.query_params.get("billing_period")
    if period is not None and not is_valid_billing_period(period):
        return None, _error(f"Invalid billing period format '{period}'. Expected YYYY-MM.")

    review_status = request.query_params.get("status")
    if review_status is not None:
        valid_statuses = {choice for choice, _label in MeterReading.Status.choices}
        if review_status not in valid_statuses:
            return None, _error(f"Invalid status '{review_status}'.")

    queryset = _base_queryset()
    if is_supervisor_or_admin(request.user):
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
            description=(
                "Exact Billing Period filter in YYYY-MM format. Invalid values "
                "return 400; a valid period with no readings returns an empty array."
            ),
        ),
        OpenApiParameter(
            "status",
            str,
            description=(
                "Exact Reading Review Status filter: pending, held, approved, or "
                "rejected. Invalid values return 400."
            ),
        ),
        OpenApiParameter(
            "reader_id",
            int,
            description=(
                "Filter by submitting Meter Reader user ID. Supervisors and "
                "Administrators only; ignored for Meter Readers."
            ),
        ),
    ],
    responses={
        200: OpenApiResponse(
            response=ReadingHistorySerializer(many=True),
            description=(
                "The caller's visible readings, newest reading date first then "
                "Water Account. No pagination in V1; no matches returns ``[]``."
            ),
            examples=[READING_HISTORY_EXAMPLE],
        ),
        400: QUERY_VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
    },
    description=(
        "List submitted readings with the submitted values, Meter Condition, "
        "remarks, Reading Review Status, rejection reason, billability, client "
        "submission identity, and a permission-checked image reference. A Meter "
        "Reader sees only their own readings and ``reader_id`` is ignored. "
        "Supervisors and Administrators see all readings read-only for support "
        "and audit and may filter by ``reader_id``. Filter by ``billing_period`` "
        "or ``status``; no match returns an empty JSON array. Cashiers, Billing "
        "Clerks, and other staff roles receive 403; anonymous callers receive 401."
    ),
)
@extend_schema(
    methods=["POST"],
    operation_id="plumber_readings_create",
    request=PlumberReadingSubmissionSerializer,
    examples=[SUBMISSION_REQUEST_EXAMPLE],
    responses={
        201: OpenApiResponse(
            response=PlumberReadingResponseSerializer,
            description=(
                "First accepted submission; one pending Meter Reading is persisted "
                "with ``idempotent_replay`` false."
            ),
            examples=[SUBMISSION_CREATED_EXAMPLE],
        ),
        200: OpenApiResponse(
            response=PlumberReadingResponseSerializer,
            description=(
                "Identical replay of the original ``client_submission_id`` payload; "
                "the original reading is returned with ``idempotent_replay`` true."
            ),
            examples=[SUBMISSION_REPLAY_EXAMPLE],
        ),
        400: SUBMISSION_VALIDATION_ERROR,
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
@permission_classes([IsAuthenticated, IsReadingHistoryReader])
@throttle_classes([PlumberUnsafeMethodThrottle])
def plumber_readings_collection_view(request):
    """Reading history (GET) sharing the path with submission replay (POST).

    GET lists the caller's own submitted readings (all readings read-only for
    supervisors and administrators). POST delegates to the shared submission
    handler so the ``plumber-readings`` alias stays behavior-identical to
    ``plumber-submission``, including the idempotent offline retry contract.
    """
    if request.method == "POST":
        return process_plumber_submission(request)
    return _history_list_response(request)


@extend_schema(
    operation_id="plumber_readings_detail",
    responses={
        200: OpenApiResponse(
            response=ReadingHistorySerializer,
            description="One reading with its submitted values and server outcome.",
            examples=[READING_DETAIL_EXAMPLE],
        ),
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: OpenApiResponse(
            response=NOT_FOUND.response,
            description=(
                "The reading does not exist or is not visible to the caller. A "
                "foreign reading is 404 for a Meter Reader so the response does "
                "not confirm that another reader's record exists."
            ),
            examples=[NOT_FOUND_EXAMPLE],
        ),
    },
    description=(
        "Retrieve one submitted reading with the submitted values, Meter "
        "Condition, remarks, Reading Review Status, rejection reason, billability, "
        "client submission identity, and image reference. A Meter Reader may "
        "retrieve only their own reading; another reader's reading is 404. "
        "Supervisors and Administrators may retrieve any reading read-only for "
        "support and audit. A nonexistent reading is also 404. Cashiers, Billing "
        "Clerks, and other staff roles receive 403; anonymous callers receive 401."
    ),
)
@api_view(["GET"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsReadingHistoryReader])
def plumber_reading_detail_view(request, reading_id):
    """Retrieve one submitted reading; foreign readings are 404."""
    try:
        reading = _base_queryset().get(pk=reading_id)
    except MeterReading.DoesNotExist:
        return _not_found()
    if not is_supervisor_or_admin(request.user) and reading.submitting_user_id != request.user.id:
        return _not_found()
    return Response(ReadingHistorySerializer(_reading_to_dict(reading)).data)
