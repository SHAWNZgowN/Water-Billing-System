import mimetypes

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import (
    TokenBlacklistSerializer,
    TokenObtainPairSerializer,
    TokenRefreshSerializer,
)
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.utils import get_md5_hash_password
from rest_framework_simplejwt.views import (
    TokenBlacklistView,
    TokenObtainPairView,
    TokenRefreshView,
)

from ..models import MeterReading
from ..permissions import (
    IsPlumberOrAdministrator,
    is_plumber,
    is_supervisor_or_admin,
)
from ..schema import (
    CONFLICT,
    FORBIDDEN,
    NOT_FOUND,
    SUBMISSION_VALIDATION_ERROR,
    THROTTLED,
    UNAUTHORIZED,
    AuthenticationErrorSerializer,
)
from ..serializers import (
    PlumberReadingResponseSerializer,
    PlumberReadingSubmissionSerializer,
)
from ..services import (
    ReadingSubmissionConflictError,
    ReadingSubmissionService,
)
from ..throttling import AuthTokenRateThrottle, PlumberSubmissionRateThrottle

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


@extend_schema_view(
    post=extend_schema(
        examples=[TOKEN_REQUEST_EXAMPLE],
        responses={
            200: OpenApiResponse(
                response=TokenObtainPairSerializer,
                description=(
                    "JWT pair issued. The access token expires after 60 minutes; "
                    "the refresh token expires after 7 days."
                ),
                examples=[TOKEN_PAIR_EXAMPLE],
            ),
            401: OpenApiResponse(
                response=AuthenticationErrorSerializer,
                description=(
                    "Invalid username/password or inactive account. Invalid credentials "
                    "return only ``detail``."
                ),
                examples=[INVALID_CREDENTIALS_EXAMPLE],
            ),
            429: THROTTLED,
        },
        description=(
            "Obtain a JWT access/refresh pair for an active user. Access tokens "
            "expire after 60 minutes and refresh tokens after 7 days; refresh "
            "rotates and blacklists the prior refresh token, and password changes "
            "immediately revoke existing tokens. The endpoint is limited to 20 "
            "requests per minute per client IP and returns 429 with Retry-After "
            "when exceeded. Any active role may obtain a token; each endpoint "
            "enforces its own role and object-level permissions."
        ),
    )
)
class ThrottledTokenObtainPairView(TokenObtainPairView):
    """JWT login endpoint protected by IP rate throttling."""

    throttle_classes = [AuthTokenRateThrottle]


class RevocationCheckedTokenRefreshSerializer(TokenRefreshSerializer):
    """Enforce CHECK_REVOKE_TOKEN on refresh tokens, matching access-token revocation."""

    def validate(self, attrs):
        refresh = self.token_class(attrs["refresh"])
        if jwt_settings.CHECK_REVOKE_TOKEN:
            user_id = refresh.payload.get(jwt_settings.USER_ID_CLAIM)
            user = get_user_model().objects.filter(**{jwt_settings.USER_ID_FIELD: user_id}).first()
            if (
                user is None
                or not user.is_active
                or refresh.payload.get(jwt_settings.REVOKE_TOKEN_CLAIM)
                != get_md5_hash_password(user.password)
            ):
                raise InvalidToken("The user's password has been changed.")
        return super().validate(attrs)


@extend_schema_view(
    post=extend_schema(
        examples=[TOKEN_REFRESH_REQUEST_EXAMPLE],
        responses={
            200: OpenApiResponse(
                response=TokenRefreshSerializer,
                description=(
                    "New access token and rotated 7-day refresh token; the previous "
                    "refresh token is blacklisted."
                ),
                examples=[TOKEN_REFRESH_EXAMPLE],
            ),
            401: OpenApiResponse(
                response=AuthenticationErrorSerializer,
                description=(
                    "Invalid, expired, blacklisted, revoked, or inactive-user "
                    "refresh token. The response identifies the token as not valid."
                ),
                examples=[INVALID_REFRESH_EXAMPLE],
            ),
            429: THROTTLED,
        },
        description=(
            "Exchange a valid refresh token for a new 60-minute access token and "
            "rotated 7-day refresh token. The previous refresh token is blacklisted on "
            "rotation, and password changes immediately revoke existing tokens. "
            "The endpoint is limited to 20 requests per minute per client IP and "
            "returns 429 with Retry-After when exceeded. A 401 means the client "
            "must authenticate again."
        ),
    )
)
class ThrottledTokenRefreshView(TokenRefreshView):
    """JWT token refresh endpoint protected by IP rate throttling."""

    serializer_class = RevocationCheckedTokenRefreshSerializer
    throttle_classes = [AuthTokenRateThrottle]


@extend_schema_view(
    post=extend_schema(
        examples=[TOKEN_REFRESH_REQUEST_EXAMPLE],
        responses={
            200: OpenApiResponse(
                response=TokenBlacklistSerializer,
                description="Refresh token blacklisted; device session invalidated.",
            ),
            401: OpenApiResponse(
                response=AuthenticationErrorSerializer,
                description="Invalid, expired, or already-blacklisted refresh token.",
                examples=[INVALID_REFRESH_EXAMPLE],
            ),
            429: THROTTLED,
        },
        description=(
            "Blacklist a refresh token to invalidate a device session on logout "
            "or device compromise. Limited to 20 requests per minute per client IP."
        ),
    )
)
class ThrottledTokenBlacklistView(TokenBlacklistView):
    """JWT refresh-token revocation endpoint protected by IP rate throttling."""

    throttle_classes = [AuthTokenRateThrottle]


@extend_schema(
    responses={200: OpenApiTypes.OBJECT, 401: UNAUTHORIZED, 403: FORBIDDEN},
    description="Authenticated Plumber/Administrator connectivity check.",
)
@api_view(["GET"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsPlumberOrAdministrator])
def plumber_smoke_test(request):
    """Protected plumber API smoke endpoint requiring JWT authentication and Plumber/Admin role."""
    return Response({"status": "ok", "role": "plumber", "user": request.user.username})


@extend_schema(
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
        "Submit one Meter Reading as JSON, multipart/form-data, or form-urlencoded. "
        "The current_reading is non-negative with at most 3 decimal places; "
        "billing_period is strict YYYY-MM, reading_date cannot be in the future, "
        "meter_condition is an enum, remarks are optional, and meter_image accepts "
        "JPEG/PNG evidence up to 5 MiB. The backend is authoritative for previous "
        "reading, consumption, abnormal status, tariff preview, and review status. "
        "Returns 201 on first creation and 200 with ``Idempotent-Replay: true`` "
        "when the same user replays an identical ``client_submission_id`` payload. "
        "Conflicting reuse returns 409 without changing the original reading."
    ),
)
@api_view(["POST"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsPlumberOrAdministrator])
@throttle_classes([PlumberSubmissionRateThrottle])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def plumber_submission_view(request):
    """Submit a meter reading and return an estimated-amount preview.

    Authentication: JWT required.
    Permissions: Plumber or Administrator role (see ``IsPlumberOrAdministrator``).
    Throttling: ``PlumberSubmissionRateThrottle`` applies per plumber/IP.
    Idempotency: when ``client_submission_id`` repeats an earlier payload the
        original reading is replayed with header ``Idempotent-Replay: true``
        and status 200; conflicting payloads return 409.
    Status codes: 201 on first creation, 200 on idempotent replay,
        400 on validation errors, 401/403 on auth failures, 409 on
        ``ReadingSubmissionConflictError``, 429 when throttled.
    """
    return process_plumber_submission(request)


def process_plumber_submission(request):
    """Shared POST handler for plumber reading submission.

    Used by both the ``plumber-submission`` endpoint and the ``plumber-readings``
    collection endpoint so the two submission aliases stay behavior-identical
    (validation, idempotency replay/conflict, assignment authorization,
    throttling scope). Returns the DRF ``Response`` for the request.
    """
    serializer = PlumberReadingSubmissionSerializer(
        data=request.data,
        context={"request": request},
    )
    serializer.is_valid(raise_exception=True)

    validated = serializer.validated_data
    try:
        result = ReadingSubmissionService.submit_reading(
            submitting_user=request.user,
            account_number=validated["account_number"],
            meter_serial_number=validated["meter_serial_number"],
            billing_period=validated["billing_period"],
            reading_date=validated["reading_date"],
            current_reading=validated["current_reading"],
            remarks=validated.get("remarks", ""),
            meter_image=validated.get("meter_image"),
            meter_condition=validated.get("meter_condition", "normal"),
            client_submission_id=validated.get("client_submission_id"),
            check_permission=False,  # Already enforced by DRF permission_classes
        )
    except ReadingSubmissionConflictError as exc:
        return Response(exc.detail, status=status.HTTP_409_CONFLICT)
    except PermissionDenied as exc:
        return Response({"detail": str(exc) or "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
    except DjangoValidationError as exc:
        # Translate domain validation failures into the existing
        # field-specific 400 response shape at the HTTP entry point.
        if hasattr(exc, "message_dict"):
            detail = dict(exc.message_dict)
            # Keep account/meter errors attributable to request fields
            # (model clean uses "meter" for belonging).
            if "meter" in detail and "meter_serial_number" not in detail:
                detail["meter_serial_number"] = detail.pop("meter")
        else:
            messages = exc.messages if hasattr(exc, "messages") and exc.messages else [str(exc)]
            detail = {"non_field_errors": messages}
        return Response(detail, status=status.HTTP_400_BAD_REQUEST)

    # Serializer is model-driven: it unpacks the service-layer result object
    # (reading + tariff + calculation + replay flag) into the response shape.
    response_serializer = PlumberReadingResponseSerializer(result)
    headers = {}
    if result.is_replay:
        headers["Idempotent-Replay"] = "true"
        status_code = status.HTTP_200_OK
    else:
        status_code = status.HTTP_201_CREATED

    return Response(response_serializer.data, status=status_code, headers=headers)


@extend_schema(
    responses={
        (200, "image/jpeg"): OpenApiTypes.BINARY,
        (200, "image/png"): OpenApiTypes.BINARY,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: OpenApiResponse(
            response=NOT_FOUND.response,
            description=(
                "The reading does not exist, or it exists but has no attached "
                'meter image. The response is ``{"detail": "..."}``.'
            ),
            examples=[IMAGE_MISSING_EXAMPLE],
        ),
    },
    description=(
        "Stream a stored meter image (JPEG or PNG) through a permission-checked "
        "endpoint. Authentication is required on every request: send "
        "``Authorization: Bearer <access>`` with the request; the URL is not a "
        "public media path and must never be treated as one or called without "
        "the token. The submitting Plumber may read their own image, Supervisors "
        "and Administrators may read any image for support and audit, other "
        "Plumbers and Cashier/Billing Clerk roles receive 403, and anonymous "
        "callers receive 401. A reading without an attached image returns 404. "
        "Success returns the image bytes with ``Content-Type: image/jpeg`` or "
        "``image/png``, plus ``X-Content-Type-Options: nosniff`` and "
        "``Content-Disposition: inline``. The client must fetch the bytes with an "
        "authenticated request (for example ``fetch`` with the Authorization "
        "header, then a blob/local file) and must not put a bare image URL into "
        "an unauthenticated image component."
    ),
)
@api_view(["GET"])
@authentication_classes([JWTAuthentication, SessionAuthentication])
@permission_classes([IsAuthenticated])
def plumber_reading_image_view(request, reading_id):
    """Securely stream meter reading image with RBAC and account-isolation.

    - Submitting plumbers can retrieve images for readings they submitted.
    - Supervisors and Administrators can retrieve any reading image.
    - Other plumbers, Cashiers, and unauthorized users receive 403 Forbidden.
    - Unauthenticated requests receive 401 Unauthorized.
    - Responses include security headers (X-Content-Type-Options: nosniff).
    """
    reading = get_object_or_404(
        MeterReading.objects.select_related("account", "submitting_user"),
        pk=reading_id,
    )
    user = request.user
    is_admin_or_super = is_supervisor_or_admin(user)
    is_submitter_plumber = reading.submitting_user_id == user.id and is_plumber(user)
    if not (is_admin_or_super or is_submitter_plumber):
        raise PermissionDenied("You do not have permission to view this meter reading image.")

    if not reading.meter_image or not reading.meter_image.name:
        return Response(
            {"detail": "Reading does not have an attached meter image."},
            status=status.HTTP_404_NOT_FOUND,
        )

    try:
        content_type, _encoding = mimetypes.guess_type(reading.meter_image.name)
        if not content_type:
            content_type = "image/jpeg"

        file_handle = reading.meter_image.open("rb")
        response = FileResponse(file_handle, content_type=content_type)
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Disposition"] = "inline"
        return response
    except (FileNotFoundError, ValueError, OSError):
        return Response(
            {"detail": "Image file not found on disk."},
            status=status.HTTP_404_NOT_FOUND,
        )
