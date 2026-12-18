"""JWT authentication and plumber connectivity endpoints."""

from django.contrib.auth import get_user_model
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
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

from ..permissions import IsPlumberOrAdministrator
from ..schema import (
    FORBIDDEN,
    INVALID_CREDENTIALS_EXAMPLE,
    INVALID_REFRESH_EXAMPLE,
    THROTTLED,
    TOKEN_PAIR_EXAMPLE,
    TOKEN_REFRESH_EXAMPLE,
    TOKEN_REFRESH_REQUEST_EXAMPLE,
    TOKEN_REQUEST_EXAMPLE,
    UNAUTHORIZED,
    AuthenticationErrorSerializer,
)
from ..throttling import AuthTokenRateThrottle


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
