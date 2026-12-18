"""Protected meter-image retrieval endpoint."""

import mimetypes

from django.core.exceptions import PermissionDenied
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.authentication import JWTAuthentication

from ..models import MeterReading
from ..permissions import is_plumber, is_supervisor_or_admin
from ..schema import FORBIDDEN, IMAGE_MISSING_EXAMPLE, NOT_FOUND, UNAUTHORIZED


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
    """Securely stream meter reading image with RBAC and account-isolation."""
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
