"""Plumber meter-reading submission endpoints."""

from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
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

from ..permissions import IsPlumberOrAdministrator
from ..schema import (
    CONFLICT,
    FORBIDDEN,
    SUBMISSION_CREATED_EXAMPLE,
    SUBMISSION_REPLAY_EXAMPLE,
    SUBMISSION_REQUEST_EXAMPLE,
    SUBMISSION_VALIDATION_ERROR,
    THROTTLED,
    UNAUTHORIZED,
)
from ..serializers import (
    PlumberReadingResponseSerializer,
    PlumberReadingSubmissionSerializer,
)
from ..services import (
    ReadingSubmissionConflictError,
    ReadingSubmissionInput,
    ReadingSubmissionService,
)
from ..throttling import PlumberSubmissionRateThrottle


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
    """Submit a meter reading and return an estimated-amount preview."""
    return process_plumber_submission(request)


def process_plumber_submission(request):
    """Shared POST handler for plumber reading submission.

    Used by both the ``plumber-submission`` endpoint and the ``plumber-readings``
    collection endpoint so the two submission aliases stay behavior-identical.
    """
    serializer = PlumberReadingSubmissionSerializer(
        data=request.data,
        context={"request": request},
    )
    serializer.is_valid(raise_exception=True)

    validated = serializer.validated_data
    try:
        result = ReadingSubmissionService.submit_reading(
            ReadingSubmissionInput(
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
        )
    except ReadingSubmissionConflictError as exc:
        return Response(exc.detail, status=status.HTTP_409_CONFLICT)
    except PermissionDenied as exc:
        return Response({"detail": str(exc) or "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
    except DjangoValidationError as exc:
        if hasattr(exc, "message_dict"):
            detail = dict(exc.message_dict)
            if "meter" in detail and "meter_serial_number" not in detail:
                detail["meter_serial_number"] = detail.pop("meter")
        else:
            messages = exc.messages if hasattr(exc, "messages") and exc.messages else [str(exc)]
            detail = {"non_field_errors": messages}
        return Response(detail, status=status.HTTP_400_BAD_REQUEST)

    response_serializer = PlumberReadingResponseSerializer(result)
    headers = {}
    if result.is_replay:
        headers["Idempotent-Replay"] = "true"
        status_code = status.HTTP_200_OK
    else:
        status_code = status.HTTP_201_CREATED

    return Response(response_serializer.data, status=status_code, headers=headers)
