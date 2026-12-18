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

TOKEN_PAIR_EXAMPLE = OpenApiExample(
    "Access and refresh pair",
    value={
        "access": (
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
            "eyJ0b2tlbl90eXBlIjoiYWNjZXNzIiwiZXhwIjoxNzc4NzI4MDAwfQ.signature"
        ),
        "refresh": (
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
            "eyJ0b2tlbl90eXBlIjoicmVmcmVzaCIsImV4cCI6MTc3OTMyMjAwMH0.signature"
        ),
    },
    response_only=True,
)
TOKEN_REFRESH_EXAMPLE = OpenApiExample(
    "Rotated access and refresh pair",
    value={
        "access": (
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
            "eyJ0b2tlbl90eXBlIjoiYWNjZXNzIiwiZXhwIjoxNzc4NzMyMDAwfQ.signature"
        ),
        "refresh": (
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
            "eyJ0b2tlbl90eXBlIjoicmVmcmVzaCIsImV4cCI6MTc3OTMyNTYwMH0.signature"
        ),
    },
    response_only=True,
)
INVALID_CREDENTIALS_EXAMPLE = OpenApiExample(
    "Invalid credentials",
    value={"detail": "No active account found with the given credentials"},
    response_only=True,
)
TOKEN_REQUEST_EXAMPLE = OpenApiExample(
    "Login credentials",
    value={
        "username": "reader.maria",
        "password": "correct horse battery staple",  # nosec B105
    },
    request_only=True,
    media_type="application/json",
)
TOKEN_REFRESH_REQUEST_EXAMPLE = OpenApiExample(
    "Refresh credential",
    value={
        "refresh": (
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
            "eyJ0b2tlbl90eXBlIjoicmVmcmVzaCIsImV4cCI6MTc3OTMyMjAwMH0.signature"
        )
    },
    request_only=True,
    media_type="application/json",
)
INVALID_REFRESH_EXAMPLE = OpenApiExample(
    "Invalid or expired refresh token",
    value={"detail": "Token is expired"},
    response_only=True,
)
IMAGE_MISSING_EXAMPLE = OpenApiExample(
    "Reading has no attached image",
    value={"detail": "Reading does not have an attached meter image."},
    response_only=True,
)
SUBMISSION_REQUEST_EXAMPLE = OpenApiExample(
    "Queued observation",
    value={
        "account_number": "ACC-2026-001",
        "meter_serial_number": "MTR-2026-001",
        "billing_period": "2026-01",
        "reading_date": "2026-01-15",
        "current_reading": "25.000",
        "remarks": "Clean meter box",
        "meter_condition": "normal",
        "client_submission_id": "c8a74e50-2d7c-48c9-bb2e-33671a5ff634",
    },
    request_only=True,
    media_type="application/json",
)
SUBMISSION_RESPONSE_BODY = {
    "reading_id": 42,
    "status": "pending",
    "account_number": "ACC-2026-001",
    "meter_serial_number": "MTR-2026-001",
    "billing_period": "2026-01",
    "reading_date": "2026-01-15",
    "current_reading": "25.000",
    "previous_reading": "10.000",
    "consumption": "15.000",
    "is_abnormal": False,
    "meter_condition": "normal",
    "route_stop_id": 101,
    "remarks": "Clean meter box",
    "tariff": {
        "id": 1,
        "name": "Residential 2026-Q1",
        "version": "Residential 2026-Q1",
        "effective_date": "2026-01-01",
    },
    "estimated_amount": "325.00",
    "breakdown": [
        {
            "tier": 1,
            "lower_bound": "0.000",
            "upper_bound": "10.000",
            "rate": "15.00",
            "consumption": "10.000",
            "amount": "150.00",
        },
        {
            "tier": 2,
            "lower_bound": "10.000",
            "upper_bound": None,
            "rate": "25.00",
            "consumption": "5.000",
            "amount": "125.00",
        },
    ],
    "client_submission_id": "c8a74e50-2d7c-48c9-bb2e-33671a5ff634",
    "meter_image": "/api/v1/plumber/readings/42/image/",
}
SUBMISSION_CREATED_EXAMPLE = OpenApiExample(
    "First submission accepted",
    value={**SUBMISSION_RESPONSE_BODY, "idempotent_replay": False},
    response_only=True,
)
SUBMISSION_REPLAY_EXAMPLE = OpenApiExample(
    "Identical queued retry replayed",
    value={**SUBMISSION_RESPONSE_BODY, "idempotent_replay": True},
    response_only=True,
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
READING_NOT_FOUND_EXAMPLE = OpenApiExample(
    "Reading not visible to the caller",
    value={"detail": "Not found."},
    response_only=True,
)
WORKLIST_ASSIGNMENT_EXAMPLE = OpenApiExample(
    "Route Assignment with ordered active stops",
    value={
        "assignment_id": 42,
        "route_id": 7,
        "route_name": "Poblacion North",
        "route_code": "R-007",
        "billing_period": "2026-01",
        "status": "active",
        "total_stops": 2,
        "completed_stops": 1,
        "remaining_stops": 1,
        "stops": [
            {
                "route_stop_id": 101,
                "sequence": 1,
                "account_number": "ACC-2026-001",
                "customer_name": "Maria Santos",
                "address": "12 Rizal Street",
                "barangay": "Poblacion",
                "account_status": "active",
                "meter_serial_number": "MTR-2026-001",
                "meter_initial_reading": "100.000",
                "meter_is_active": True,
                "is_writable": False,
                "previous_reading": "110.000",
                "reading_state": "pending",
                "reading_id": 555,
                "current_reading": "120.500",
                "consumption": "10.500",
                "is_abnormal": False,
                "meter_condition": "normal",
                "has_image": True,
                "image_url": "/api/v1/plumber/readings/555/image/",
            },
            {
                "route_stop_id": 102,
                "sequence": 2,
                "account_number": "ACC-2026-002",
                "customer_name": "Jose Cruz",
                "address": "48 Mabini Street",
                "barangay": "Poblacion",
                "account_status": "active",
                "meter_serial_number": "MTR-2026-002",
                "meter_initial_reading": "40.000",
                "meter_is_active": True,
                "is_writable": True,
                "previous_reading": "145.000",
                "reading_state": "not_started",
                "reading_id": None,
                "current_reading": None,
                "consumption": None,
                "is_abnormal": False,
                "meter_condition": None,
                "has_image": False,
                "image_url": None,
            },
        ],
    },
    response_only=True,
)
