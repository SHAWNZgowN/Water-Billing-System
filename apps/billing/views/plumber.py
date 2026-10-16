import mimetypes

from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import FileResponse
from django.shortcuts import get_object_or_404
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
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

from ..models import MeterReading
from ..permissions import (
    IsPlumberOrAdministrator,
    is_plumber,
    is_supervisor_or_admin,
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


class ThrottledTokenObtainPairView(TokenObtainPairView):
    """JWT login endpoint protected by IP rate throttling."""

    throttle_classes = [AuthTokenRateThrottle]


class ThrottledTokenRefreshView(TokenRefreshView):
    """JWT token refresh endpoint protected by IP rate throttling."""

    throttle_classes = [AuthTokenRateThrottle]


@api_view(["GET"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsPlumberOrAdministrator])
def plumber_smoke_test(request):
    """Protected plumber API smoke endpoint requiring JWT authentication and Plumber/Admin role."""
    return Response({"status": "ok", "role": "plumber", "user": request.user.username})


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
