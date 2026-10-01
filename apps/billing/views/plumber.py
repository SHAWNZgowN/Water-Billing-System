import os

from django.core.exceptions import PermissionDenied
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
    MeterReadingService,
    ReadingSubmissionConflictError,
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
    """Protected plumber reading submission endpoint requiring JWT and Plumber/Admin role.

    Validates meter reading payload, executes server calculation, creates a Pending reading,
    and returns estimated amount preview without creating an official Bill.
    """
    serializer = PlumberReadingSubmissionSerializer(
        data=request.data,
        context={"request": request},
    )
    serializer.is_valid(raise_exception=True)

    validated = serializer.validated_data
    try:
        result = MeterReadingService.submit_reading(
            submitting_user=request.user,
            account=validated["account"],
            meter=validated["meter"],
            billing_period=validated["billing_period"],
            reading_date=validated["reading_date"],
            current_reading=validated["current_reading"],
            remarks=validated.get("remarks", ""),
            meter_image=validated.get("meter_image"),
            client_submission_id=validated.get("client_submission_id"),
            check_permission=False,  # Already enforced by DRF permission_classes
        )
    except ReadingSubmissionConflictError as exc:
        return Response(exc.detail, status=status.HTTP_409_CONFLICT)

    reading = result.reading
    tariff = result.tariff
    calc_result = result.calc_result
    is_replay = result.is_replay

    response_data = {
        "reading_id": reading.pk,
        "id": reading.pk,
        "status": reading.status,
        "account_number": reading.account.account_number,
        "meter_serial_number": reading.meter.serial_number,
        "billing_period": reading.billing_period,
        "reading_date": reading.reading_date,
        "current_reading": reading.current_reading,
        "previous_reading": reading.previous_reading,
        "consumption": reading.consumption,
        "is_abnormal": reading.is_abnormal,
        "remarks": reading.remarks,
        "tariff_id": tariff.pk,
        "tariff_version": tariff.name,
        "tariff": {
            "id": tariff.pk,
            "name": tariff.name,
            "version": tariff.name,
            "effective_date": tariff.effective_date,
        },
        "estimated_amount": calc_result["total_amount"],
        "breakdown": calc_result.get("breakdown", []),
        "client_submission_id": reading.client_submission_id,
        "idempotent_replay": is_replay,
        "meter_image": reading.meter_image.url if reading.meter_image else None,
    }
    response_serializer = PlumberReadingResponseSerializer(response_data)
    headers = {}
    if is_replay:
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
        content_type = "image/jpeg"
        ext = os.path.splitext(reading.meter_image.name)[1].lower()
        if ext == ".png":
            content_type = "image/png"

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
