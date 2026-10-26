"""Shared OpenAPI response metadata for the mobile Plumber API contract.

Keeps error shapes and status descriptions consistent across the mobile
endpoints. These serializers exist only for schema generation; views return
DRF's standard error payloads.
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiResponse
from rest_framework import serializers


class DetailErrorSerializer(serializers.Serializer):
    """Standard single-message error payload (``{"detail": "..."}``)."""

    detail = serializers.CharField()


class AuthenticationErrorSerializer(serializers.Serializer):
    """401 payload for invalid credentials or a rejected JWT.

    Invalid login and refresh credentials return only ``detail``. A rejected
    access token also includes ``code`` and, for JWT validation failures, a
    ``messages`` list describing each token error.
    """

    detail = serializers.CharField(help_text="Human-readable authentication error.")
    code = serializers.CharField(
        required=False,
        help_text="Machine-readable error code, for example token_not_valid.",
    )
    messages = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        help_text="JWT validation details for an invalid or expired access token.",
    )


class IdempotencyConflictErrorSerializer(serializers.Serializer):
    """Conflict payload returned when a queued UUID is reused with new data."""

    detail = serializers.CharField()
    code = serializers.CharField(default="idempotency_conflict")
    client_submission_id = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )


DETAIL_ERROR = OpenApiResponse(
    response=DetailErrorSerializer,
    description="Single-message error payload.",
)
UNAUTHORIZED = OpenApiResponse(
    response=AuthenticationErrorSerializer,
    description=(
        "Authentication failed: missing, malformed, expired, or invalid token or "
        "credentials (401). Invalid login and refresh credentials may return only "
        '``{"detail": "..."}``.'
    ),
    examples=[
        OpenApiExample(
            "Invalid or expired access token",
            value={
                "detail": "Given token not valid for any token type",
                "code": "token_not_valid",
                "messages": [
                    {
                        "token_class": "AccessToken",  # nosec B105
                        "token_type": "access",  # nosec B105
                        "message": "Token is invalid or expired",
                    }
                ],
            },
            response_only=True,
        ),
        OpenApiExample(
            "Missing credentials",
            value={"detail": "Authentication credentials were not provided."},
            response_only=True,
        ),
    ],
)
FORBIDDEN = OpenApiResponse(
    response=DetailErrorSerializer,
    description="Authenticated user lacks the required role or object access (403).",
    examples=[
        OpenApiExample(
            "Role or object access denied",
            value={"detail": "You do not have permission to perform this action."},
            response_only=True,
        )
    ],
)
NOT_FOUND = OpenApiResponse(
    response=DetailErrorSerializer,
    description="Record does not exist, is not visible to the caller, or has no image (404).",
    examples=[
        OpenApiExample("Record not found", value={"detail": "Not found."}, response_only=True)
    ],
)
QUERY_VALIDATION_ERROR = OpenApiResponse(
    response=DetailErrorSerializer,
    description=(
        "Invalid query parameter. ``billing_period`` must be YYYY-MM, ``status`` "
        "must be a documented enum value, and ``reader_id`` must be an integer (400)."
    ),
    examples=[
        OpenApiExample(
            "Invalid billing period",
            value={"detail": "Invalid billing period format '2026-13'. Expected YYYY-MM."},
            response_only=True,
        ),
        OpenApiExample(
            "Invalid review status",
            value={"detail": "Invalid status 'waiting'."},
            response_only=True,
        ),
        OpenApiExample(
            "Invalid reader id",
            value={"detail": "Invalid reader_id."},
            response_only=True,
        ),
    ],
)
PERIOD_VALIDATION_ERROR = OpenApiResponse(
    response=DetailErrorSerializer,
    description="Invalid ``billing_period`` query parameter; expected YYYY-MM (400).",
    examples=[
        OpenApiExample(
            "Invalid billing period",
            value={"detail": "Invalid billing period format '2026-13'. Expected YYYY-MM."},
            response_only=True,
        )
    ],
)
CONFLICT = OpenApiResponse(
    response=IdempotencyConflictErrorSerializer,
    description=(
        "A client_submission_id was reused with a different payload; the original "
        "reading is unchanged (409)."
    ),
    examples=[
        OpenApiExample(
            "Idempotency conflict",
            value={
                "detail": (
                    "A submission with this client_submission_id already exists "
                    "with different payload data."
                ),
                "code": "idempotency_conflict",
                "client_submission_id": [
                    "A submission with this client_submission_id already exists "
                    "with different payload data."
                ],
            },
            response_only=True,
        )
    ],
)
SUBMISSION_VALIDATION_ERROR = OpenApiResponse(
    response=OpenApiTypes.OBJECT,
    description=(
        "Non-retryable validation or domain error. Keys identify request fields and "
        "values are message lists; image type, content, and size failures also return 400."
    ),
    examples=[
        OpenApiExample(
            "Invalid reading precision",
            value={"current_reading": ["Ensure that there are no more than 3 decimal places."]},
            response_only=True,
        ),
        OpenApiExample(
            "Duplicate account period",
            value={
                "billing_period": [
                    "Reading for account 'ACC-2026-001' and period '2026-01' already exists."
                ]
            },
            response_only=True,
        ),
        OpenApiExample(
            "Image upload rejected",
            value={"meter_image": ["Image size exceeds the maximum allowed limit of 5 MB."]},
            response_only=True,
        ),
    ],
)
THROTTLED = OpenApiResponse(
    response=DetailErrorSerializer,
    description="Rate limit exceeded; the Retry-After header states when to retry (429).",
    examples=[
        OpenApiExample(
            "Throttled request",
            value={"detail": "Request was throttled. Expected available in 42 seconds."},
            response_only=True,
        )
    ],
)
