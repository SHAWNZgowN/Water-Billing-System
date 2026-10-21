"""Shared OpenAPI response metadata for the mobile Plumber API contract.

Keeps error shapes and status descriptions consistent across the mobile
endpoints. These serializers exist only for schema generation; views return
DRF's standard error payloads.
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse
from rest_framework import serializers


class DetailErrorSerializer(serializers.Serializer):
    """Standard single-message error payload (``{"detail": "..."}``)."""

    detail = serializers.CharField()


DETAIL_ERROR = OpenApiResponse(
    response=DetailErrorSerializer,
    description="Single-message error payload.",
)
VALIDATION_ERROR = OpenApiResponse(
    response=OpenApiTypes.OBJECT,
    description="Validation error; keys are request field names and values are message lists.",
)
UNAUTHORIZED = OpenApiResponse(
    response=DetailErrorSerializer,
    description=(
        "Authentication failed: missing, malformed, expired, or invalid token or "
        "credentials (401)."
    ),
)
FORBIDDEN = OpenApiResponse(
    response=DetailErrorSerializer,
    description="Authenticated user lacks the required role or object access (403).",
)
NOT_FOUND = OpenApiResponse(
    response=DetailErrorSerializer,
    description="Record does not exist, is not visible to the caller, or has no image (404).",
)
CONFLICT = OpenApiResponse(
    response=DetailErrorSerializer,
    description=(
        "A client_submission_id was reused with a different payload; the original "
        "reading is unchanged (409)."
    ),
)
THROTTLED = OpenApiResponse(
    response=DetailErrorSerializer,
    description="Rate limit exceeded; the Retry-After header states when to retry (429).",
)
