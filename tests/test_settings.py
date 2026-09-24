import os

import pytest
from django.core.exceptions import ImproperlyConfigured


class TestProductionSettings:
    def test_production_requires_secret_key(self):
        """Production settings raise ImproperlyConfigured if DJANGO_SECRET_KEY is missing."""
        env_backup = os.environ.pop("DJANGO_SECRET_KEY", None)
        os.environ.pop("ALLOWED_HOSTS", None)
        try:
            with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
                import importlib

                import config.settings.production as prod

                importlib.reload(prod)
        finally:
            if env_backup:
                os.environ["DJANGO_SECRET_KEY"] = env_backup

    def test_production_requires_allowed_hosts(self):
        """Production settings raise ImproperlyConfigured if ALLOWED_HOSTS is missing."""
        os.environ["DJANGO_SECRET_KEY"] = "test-key-for-checking"
        os.environ.pop("ALLOWED_HOSTS", None)
        try:
            with pytest.raises(ImproperlyConfigured, match="ALLOWED_HOSTS"):
                import importlib

                import config.settings.production as prod

                importlib.reload(prod)
        finally:
            os.environ.pop("DJANGO_SECRET_KEY", None)

    def test_production_has_secure_settings(self):
        """Verify production security flags are set."""
        os.environ["DJANGO_SECRET_KEY"] = "test-key-for-checking"
        os.environ["ALLOWED_HOSTS"] = "example.com"
        try:
            import importlib

            import config.settings.production as prod

            importlib.reload(prod)
            assert prod.DEBUG is False
            assert prod.SECURE_SSL_REDIRECT is True
            assert prod.SESSION_COOKIE_SECURE is True
            assert prod.CSRF_COOKIE_SECURE is True
            assert prod.SECURE_HSTS_SECONDS == 31536000
            assert prod.SECURE_HSTS_INCLUDE_SUBDOMAINS is True
            assert prod.SECURE_HSTS_PRELOAD is True
            assert prod.SECURE_CONTENT_TYPE_NOSNIFF is True
            assert prod.X_FRAME_OPTIONS == "DENY"
        finally:
            os.environ.pop("DJANGO_SECRET_KEY", None)
            os.environ.pop("ALLOWED_HOSTS", None)


class TestBaseSettings:
    def test_csrf_middleware_enabled(self, settings):
        assert "django.middleware.csrf.CsrfViewMiddleware" in settings.MIDDLEWARE

    def test_clickjacking_middleware_enabled(self, settings):
        assert "django.middleware.clickjacking.XFrameOptionsMiddleware" in settings.MIDDLEWARE

    def test_session_auth_in_drf(self, settings):
        auth_classes = settings.REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]
        assert "rest_framework.authentication.SessionAuthentication" in auth_classes

    def test_no_token_auth_in_drf(self, settings):
        """JWT, OAuth, and token authentication are explicitly excluded (AC #9)."""
        auth_classes = settings.REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]
        assert "rest_framework.authentication.TokenAuthentication" not in auth_classes
        assert "rest_framework.authentication.BasicAuthentication" not in auth_classes
        # Exactly one auth class — session only
        assert len(auth_classes) == 1

    def test_drf_default_requires_auth(self, settings):
        perm_classes = settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]
        assert "rest_framework.permissions.IsAuthenticated" in perm_classes

    def test_password_validators_configured(self, settings):
        assert len(settings.AUTH_PASSWORD_VALIDATORS) >= 4

    def test_argon2_configured_as_primary_hasher(self, settings):
        assert settings.PASSWORD_HASHERS[0] == "django.contrib.auth.hashers.Argon2PasswordHasher"

    def test_fallback_password_hashers_configured(self, settings):
        assert "django.contrib.auth.hashers.PBKDF2PasswordHasher" in settings.PASSWORD_HASHERS
        assert "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher" in settings.PASSWORD_HASHERS

    def test_simple_jwt_configured_without_hardcoded_secrets(self, settings):
        from datetime import timedelta

        from rest_framework_simplejwt.settings import api_settings

        assert api_settings.ACCESS_TOKEN_LIFETIME == timedelta(minutes=60)
        assert api_settings.REFRESH_TOKEN_LIFETIME == timedelta(days=7)
        assert api_settings.ROTATE_REFRESH_TOKENS is False
        assert api_settings.SIGNING_KEY == settings.SECRET_KEY
