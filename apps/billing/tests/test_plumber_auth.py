from datetime import timedelta

import pytest
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import PBKDF2PasswordHasher, identify_hasher
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.utils import timezone
from rest_framework import status
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.billing.permissions import (
    PLUMBER_GROUP_NAME,
    IsPlumberOrAdministrator,
    is_plumber,
    is_plumber_or_admin,
)


@pytest.fixture
def plumber_group(db):
    group, _ = Group.objects.get_or_create(name=PLUMBER_GROUP_NAME)
    return group


@pytest.fixture
def plumber_user(db, plumber_group):
    user = User.objects.create_user(
        username="plumber_joe",
        password="ValidPlumberPass123!",
        is_staff=False,
        is_active=True,
    )
    user.groups.add(plumber_group)
    return user


@pytest.fixture
def plumber_tokens(api_client, plumber_user):
    response = api_client.post(
        "/api/v1/token/",
        {"username": "plumber_joe", "password": "ValidPlumberPass123!"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    return response.json()


@pytest.fixture
def admin_user_with_group(db):
    admin_group, _ = Group.objects.get_or_create(name="Administrator")
    user = User.objects.create_user(
        username="admin_ops",
        password="ValidAdminPass123!",
        is_staff=True,
        is_active=True,
    )
    user.groups.add(admin_group)
    return user


@pytest.fixture
def cashier_user_with_group(db):
    cashier_group, _ = Group.objects.get_or_create(name="Cashier")
    user = User.objects.create_user(
        username="cashier_role",
        password="ValidCashierPass123!",
        is_staff=True,
        is_active=True,
    )
    user.groups.add(cashier_group)
    return user


@pytest.mark.django_db
class TestPasswordHashers:
    def test_argon2_is_first_hasher(self):
        """Argon2PasswordHasher must be the primary password hasher in base settings."""
        import config.settings.base as base_settings

        assert (
            base_settings.PASSWORD_HASHERS[0] == "django.contrib.auth.hashers.Argon2PasswordHasher"
        )

    def test_fallback_hashers_configured(self):
        """PBKDF2 and other fallback hashers must remain configured for existing users."""
        assert "django.contrib.auth.hashers.PBKDF2PasswordHasher" in settings.PASSWORD_HASHERS
        assert "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher" in settings.PASSWORD_HASHERS

    def test_new_password_stored_with_argon2(self, settings):
        """Newly created passwords must be hashed using the Argon2 algorithm identifier."""
        import config.settings.base as base_settings

        settings.PASSWORD_HASHERS = base_settings.PASSWORD_HASHERS
        user = User.objects.create_user(username="new_argon_user", password="secure_password_123")
        hasher = identify_hasher(user.password)
        assert hasher.algorithm == "argon2"
        assert user.password.startswith("argon2")
        assert user.check_password("secure_password_123")

    def test_existing_pbkdf2_user_can_authenticate(self, settings):
        """Existing PBKDF2 users authenticate and automatically upgrade to Argon2."""
        import config.settings.base as base_settings

        settings.PASSWORD_HASHERS = base_settings.PASSWORD_HASHERS
        pbkdf2_hasher = PBKDF2PasswordHasher()
        encoded = pbkdf2_hasher.encode("legacy_secret_password", "testsalt1234")
        assert encoded.startswith("pbkdf2_sha256$")

        user = User.objects.create(
            username="legacy_pbkdf2_user",
            password=encoded,
            is_active=True,
        )

        authenticated = authenticate(
            username="legacy_pbkdf2_user", password="legacy_secret_password"
        )
        assert authenticated == user
        user.refresh_from_db()
        assert user.password.startswith("argon2")
        assert user.check_password("legacy_secret_password")


@pytest.mark.django_db
class TestPlumberGroupProvisioning:
    def test_plumber_group_provisioned(self):
        """Plumber group must be provisioned by the management command."""
        call_command("provision_groups")
        assert Group.objects.filter(name=PLUMBER_GROUP_NAME).exists()

    def test_idempotent_group_provisioning(self):
        """Running provision_groups multiple times must not duplicate the Plumber group."""
        call_command("provision_groups")
        call_command("provision_groups")
        assert Group.objects.filter(name=PLUMBER_GROUP_NAME).count() == 1


@pytest.mark.django_db
class TestJWTConfigurationAndEndpoints:
    def test_jwt_settings_configuration(self):
        """Token lifetimes and secrets must be explicitly configured through settings."""
        assert api_settings.ACCESS_TOKEN_LIFETIME == timedelta(minutes=60)
        assert api_settings.REFRESH_TOKEN_LIFETIME == timedelta(days=7)
        assert api_settings.ROTATE_REFRESH_TOKENS is True
        assert api_settings.BLACKLIST_AFTER_ROTATION is True
        assert api_settings.CHECK_REVOKE_TOKEN is True
        assert api_settings.SIGNING_KEY == settings.SECRET_KEY
        assert api_settings.ALGORITHM == "HS256"

    def test_plumber_obtain_token_success(self, api_client, plumber_user):
        """Valid plumber credentials receive usable access and refresh tokens."""
        response = api_client.post(
            "/api/v1/token/",
            {"username": "plumber_joe", "password": "ValidPlumberPass123!"},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "access" in data
        assert "refresh" in data
        assert len(data["access"]) > 20
        assert len(data["refresh"]) > 20

    def test_invalid_credentials_reject_without_user_enumeration(self, api_client, plumber_user):
        """Invalid credentials receive non-success without revealing username existence."""
        # Case 1: Existing username, wrong password
        resp_wrong_pw = api_client.post(
            "/api/v1/token/",
            {"username": "plumber_joe", "password": "WrongPassword999!"},
            format="json",
        )
        assert resp_wrong_pw.status_code == status.HTTP_401_UNAUTHORIZED

        # Case 2: Non-existent username
        resp_nonexistent = api_client.post(
            "/api/v1/token/",
            {"username": "non_existent_plumber_xyz", "password": "WrongPassword999!"},
            format="json",
        )
        assert resp_nonexistent.status_code == status.HTTP_401_UNAUTHORIZED

        # Both must return identical response format to avoid user enumeration
        assert resp_wrong_pw.json() == resp_nonexistent.json()

    def test_refresh_token_yields_new_access_token(self, api_client, plumber_tokens):
        """Valid refresh token rotates refresh token and blacklists the prior one."""
        refresh_token = plumber_tokens["refresh"]
        response = api_client.post(
            "/api/v1/token/refresh/",
            {"refresh": refresh_token},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "access" in data
        assert "refresh" in data
        assert data["refresh"] != refresh_token
        assert len(data["access"]) > 20

        # Replaying the rotated-out refresh token must be rejected.
        replayed = api_client.post(
            "/api/v1/token/refresh/",
            {"refresh": refresh_token},
            format="json",
        )
        assert replayed.status_code == status.HTTP_401_UNAUTHORIZED

    def test_password_change_revokes_existing_access_and_refresh_tokens(
        self, api_client, plumber_user, plumber_tokens
    ):
        """Changing a user's password immediately invalidates access and refresh tokens."""
        plumber_user.set_password("NewRotatedPass456!")
        plumber_user.save(update_fields=["password"])

        access_resp = api_client.get(
            "/api/v1/plumber/smoke/",
            HTTP_AUTHORIZATION=f"Bearer {plumber_tokens['access']}",
        )
        assert access_resp.status_code == status.HTTP_401_UNAUTHORIZED

        refresh_resp = api_client.post(
            "/api/v1/token/refresh/",
            {"refresh": plumber_tokens["refresh"]},
            format="json",
        )
        assert refresh_resp.status_code == status.HTTP_401_UNAUTHORIZED

    def test_token_blacklist_invalidates_device_session(self, api_client, plumber_tokens):
        """Posting a refresh token to /api/v1/token/blacklist/ prevents further refreshes."""
        blacklist_resp = api_client.post(
            "/api/v1/token/blacklist/",
            {"refresh": plumber_tokens["refresh"]},
            format="json",
        )
        assert blacklist_resp.status_code == status.HTTP_200_OK

        refresh_resp = api_client.post(
            "/api/v1/token/refresh/",
            {"refresh": plumber_tokens["refresh"]},
            format="json",
        )
        assert refresh_resp.status_code == status.HTTP_401_UNAUTHORIZED

    def test_invalid_refresh_token_denied(self, api_client):
        """Invalid refresh token returns 401 unauthorized."""
        response = api_client.post(
            "/api/v1/token/refresh/",
            {"refresh": "invalid-token-payload-xyz"},
            format="json",
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_expired_refresh_token_denied(self, api_client, plumber_user):
        """Expired refresh tokens cannot obtain a new access token."""
        refresh = RefreshToken.for_user(plumber_user)
        refresh.set_exp(
            from_time=timezone.now() - timedelta(days=8),
            lifetime=timedelta(days=7),
        )
        response = api_client.post(
            "/api/v1/token/refresh/",
            {"refresh": str(refresh)},
            format="json",
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"].startswith("Token is")

    def test_expired_access_token_returns_documented_401_shape(self, api_client, plumber_user):
        """Expired access tokens are rejected with token_not_valid metadata."""
        access = AccessToken.for_user(plumber_user)
        access.set_exp(
            from_time=timezone.now() - timedelta(hours=2),
            lifetime=timedelta(minutes=1),
        )
        response = api_client.get(
            "/api/v1/plumber/worklist/",
            HTTP_AUTHORIZATION=f"Bearer {access}",
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        data = response.json()
        assert data["code"] == "token_not_valid"
        assert data["messages"][0]["token_class"] == "AccessToken"

    def test_refresh_token_cannot_authenticate_protected_endpoint(self, api_client, plumber_user):
        """A refresh token is not accepted as a bearer access token."""
        refresh = RefreshToken.for_user(plumber_user)
        response = api_client.get(
            "/api/v1/plumber/worklist/",
            HTTP_AUTHORIZATION=f"Bearer {refresh}",
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["code"] == "token_not_valid"


@pytest.mark.django_db
class TestPlumberRBACAndProtectedEndpoints:
    def test_anonymous_denied_plumber_endpoints(self, api_client):
        """Anonymous requests to plumber-protected endpoints are denied."""
        response = api_client.get("/api/v1/plumber/smoke/")
        assert response.status_code in [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN]

        response_sub = api_client.post("/api/v1/plumber/submission/")
        assert response_sub.status_code in [
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        ]

    def test_plumber_permitted_plumber_endpoints(self, api_client, plumber_tokens):
        """Authenticated plumber with valid JWT is permitted access."""
        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {plumber_tokens['access']}")

        smoke_resp = api_client.get("/api/v1/plumber/smoke/")
        assert smoke_resp.status_code == status.HTTP_200_OK
        assert smoke_resp.json()["status"] == "ok"

        sub_resp = api_client.post("/api/v1/plumber/submission/")
        assert sub_resp.status_code in [
            status.HTTP_200_OK,
            status.HTTP_201_CREATED,
            status.HTTP_400_BAD_REQUEST,
        ]

    def test_admin_permitted_operational_support(self, api_client, admin_user_with_group):
        """Administrator is permitted for operational support per existing conventions."""
        token_resp = api_client.post(
            "/api/v1/token/",
            {"username": "admin_ops", "password": "ValidAdminPass123!"},
            format="json",
        )
        assert token_resp.status_code == status.HTTP_200_OK
        admin_tokens = token_resp.json()

        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_tokens['access']}")
        smoke_resp = api_client.get("/api/v1/plumber/smoke/")
        assert smoke_resp.status_code == status.HTTP_200_OK

        sub_resp = api_client.post("/api/v1/plumber/submission/")
        assert sub_resp.status_code in [
            status.HTTP_200_OK,
            status.HTTP_201_CREATED,
            status.HTTP_400_BAD_REQUEST,
        ]

    def test_non_plumber_user_denied_submission_access(self, api_client, cashier_user_with_group):
        """A user without the Plumber or Administrator role is denied plumber submission access."""
        token_resp = api_client.post(
            "/api/v1/token/",
            {"username": "cashier_role", "password": "ValidCashierPass123!"},
            format="json",
        )
        assert token_resp.status_code == status.HTTP_200_OK
        tokens = token_resp.json()

        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        smoke_resp = api_client.get("/api/v1/plumber/smoke/")
        assert smoke_resp.status_code == status.HTTP_403_FORBIDDEN

        sub_resp = api_client.post("/api/v1/plumber/submission/")
        assert sub_resp.status_code == status.HTTP_403_FORBIDDEN

    def test_permission_class_unit_checks(
        self, plumber_user, admin_user_with_group, cashier_user_with_group
    ):
        """Unit checks for IsPlumberOrAdministrator and helper functions."""
        perm = IsPlumberOrAdministrator()

        class DummyRequest:
            def __init__(self, user):
                self.user = user

        assert is_plumber(plumber_user) is True
        assert is_plumber(cashier_user_with_group) is False
        assert is_plumber(None) is False

        assert is_plumber_or_admin(plumber_user) is True
        assert is_plumber_or_admin(admin_user_with_group) is True
        assert is_plumber_or_admin(cashier_user_with_group) is False

        assert perm.has_permission(DummyRequest(plumber_user), None) is True
        assert perm.has_permission(DummyRequest(admin_user_with_group), None) is True
        assert perm.has_permission(DummyRequest(cashier_user_with_group), None) is False


@pytest.mark.django_db
class TestExistingAuthFlowsPreserved:
    def test_existing_smoke_test_preserved(self, client, staff_user):
        """Session-authenticated staff user continues to access /api/v1/ smoke endpoint."""
        client.force_login(staff_user)
        response = client.get("/api/v1/")
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {"status": "ok"}

    def test_admin_session_login_preserved(self, client, admin_user_with_group):
        """Existing Django admin session login flow functions properly."""
        login_success = client.login(username="admin_ops", password="ValidAdminPass123!")
        assert login_success is True
        response = client.get("/admin/")
        assert response.status_code == status.HTTP_200_OK
