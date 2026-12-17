"""Meter Reader reading-history API.

Thin HTTP/OpenAPI adapter over ``apps.billing.queries.history``.
"""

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

from ..pagination import parse_limit_offset
from ..permissions import IsReadingHistoryReader
from ..queries.history import (
    filter_reading_history,
    get_reading_history_entry,
    reading_to_dict,
)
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


def _history_list_response(request):
    try:
        limit, offset = parse_limit_offset(request.query_params, default_limit=100, max_limit=200)
        queryset = filter_reading_history(
            user=request.user,
            billing_period=request.query_params.get("billing_period"),
            status=request.query_params.get("status"),
            reader_id=request.query_params.get("reader_id"),
        )
    except ValueError as exc:
        return _error(str(exc))

    total = queryset.count()
    entries = [reading_to_dict(reading) for reading in queryset[offset : offset + limit]]
    response = Response(ReadingHistorySerializer(entries, many=True).data)
    response["X-Total-Count"] = str(total)
    response["X-Limit"] = str(limit)
    response["X-Offset"] = str(offset)
    return response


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
        OpenApiParameter(
            "limit",
            int,
            description=(
                "Maximum number of readings to return (1-200, default 100). "
                "Total count is returned in X-Total-Count."
            ),
        ),
        OpenApiParameter(
            "offset",
            int,
            description="Zero-based pagination offset (default 0).",
        ),
    ],
    responses={
        200: OpenApiResponse(
            response=ReadingHistorySerializer(many=True),
            description=(
                "The caller's visible readings, newest reading date first then "
                "Water Account. Bounded by optional limit/offset with "
                "X-Total-Count header; no matches returns ``[]``."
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
        "or ``status``; no match returns an empty JSON array. Supports optional "
        "``limit`` and ``offset`` pagination while returning a v1-compatible JSON "
        "array with ``X-Total-Count``, ``X-Limit``, and ``X-Offset`` headers. "
        "Cashiers, Billing Clerks, and other staff roles receive 403; anonymous "
        "callers receive 401."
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
    """Reading history (GET) sharing the path with submission replay (POST)."""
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
    reading = get_reading_history_entry(user=request.user, reading_id=reading_id)
    if reading is None:
        return _not_found()
    return Response(ReadingHistorySerializer(reading_to_dict(reading)).data)
