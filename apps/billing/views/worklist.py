"""Meter Reader route worklist API for Issue #46.

Thin HTTP/OpenAPI adapter over ``apps.billing.queries.worklist``.
"""

from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.authentication import JWTAuthentication

from ..pagination import parse_limit_offset
from ..permissions import IsPlumberOrAdministrator
from ..queries.worklist import (
    build_worklist_entries,
    filter_worklist_assignments,
    get_worklist_assignment,
)
from ..schema import (
    FORBIDDEN,
    NOT_FOUND,
    PERIOD_VALIDATION_ERROR,
    QUERY_VALIDATION_ERROR,
    UNAUTHORIZED,
    WORKLIST_ASSIGNMENT_EXAMPLE,
)
from ..serializers.worklist import WorklistAssignmentSerializer


def _error(detail):
    return Response({"detail": detail}, status=status.HTTP_400_BAD_REQUEST)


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
        OpenApiParameter(
            "limit",
            int,
            description=(
                "Maximum number of assignments to return (1-200, default 50). "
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
            response=WorklistAssignmentSerializer(many=True),
            description=(
                "Active Route Assignments ordered by newest Billing Period first, "
                "then Route name. Each assignment contains active Route Stops in "
                "ascending sequence order."
            ),
            examples=[WORKLIST_ASSIGNMENT_EXAMPLE],
        ),
        400: QUERY_VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
    },
    description=(
        "List the authenticated Meter Reader's active Route Assignments with "
        "ordered active Route Stops, progress totals, and current-period reading "
        "state. Route Stops are ordered by ascending ``sequence``. Meter Readers "
        "see only their own assignments; ``reader_id`` and ``status`` are ignored "
        "for them. Administrators see active assignments by default and may filter "
        "by ``reader_id``, ``billing_period``, and ``status``. Supports optional "
        "``limit`` and ``offset`` pagination while returning a v1-compatible JSON "
        "array with ``X-Total-Count``, ``X-Limit``, and ``X-Offset`` headers. "
        "Supervisors and other roles receive 403."
    ),
)
@api_view(["GET"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsPlumberOrAdministrator])
def plumber_worklist_view(request):
    """List the caller's active route assignments with ordered stops."""
    try:
        limit, offset = parse_limit_offset(request.query_params, default_limit=50, max_limit=200)
        queryset = filter_worklist_assignments(
            user=request.user,
            billing_period=request.query_params.get("billing_period"),
            status=request.query_params.get("status"),
            reader_id=request.query_params.get("reader_id"),
        )
    except ValueError as exc:
        return _error(str(exc))

    total = queryset.count()
    entries = build_worklist_entries(queryset[offset : offset + limit])
    response = Response(WorklistAssignmentSerializer(entries, many=True).data)
    response["X-Total-Count"] = str(total)
    response["X-Limit"] = str(limit)
    response["X-Offset"] = str(offset)
    return response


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
        200: OpenApiResponse(
            response=WorklistAssignmentSerializer,
            description=(
                "One Route Assignment with active Route Stops in ascending "
                "sequence order and current-period progress totals."
            ),
            examples=[WORKLIST_ASSIGNMENT_EXAMPLE],
        ),
        400: PERIOD_VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
    description=(
        "Retrieve one Route Assignment worklist with its active Route Stops in "
        "ascending ``sequence`` order. Meter Readers may retrieve only their own "
        "active assignments; foreign, completed, cancelled, or period-mismatched "
        "assignments return 404. Administrators may inspect any assignment for "
        "support. Supervisors and other roles receive 403."
    ),
)
@api_view(["GET"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsPlumberOrAdministrator])
def plumber_worklist_detail_view(request, assignment_id):
    """Retrieve a single assignment worklist; foreign assignments are 404."""
    try:
        assignment = get_worklist_assignment(
            user=request.user,
            assignment_id=assignment_id,
            billing_period=request.query_params.get("billing_period"),
        )
    except ValueError as exc:
        return _error(str(exc))

    if assignment is None:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)

    (entry,) = build_worklist_entries([assignment])
    return Response(WorklistAssignmentSerializer(entry).data)
