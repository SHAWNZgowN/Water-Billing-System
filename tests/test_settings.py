import os

import pytest
from django.core.exceptions import ImproperlyConfigured


class TestDevelopmentSettings:
    def test_development_allows_local_and_android_emulator_hosts(self, monkeypatch, client):
        """Development settings allow localhost, 127.0.0.1, and 10.0.2.2 by default."""
        import importlib

        from django.test import override_settings

        monkeypatch.delenv("ALLOWED_HOSTS", raising=False)
        import config.settings.development as dev

        importlib.reload(dev)
        assert dev.ALLOWED_HOSTS == ["localhost", "127.0.0.1", "10.0.2.2"]

        with override_settings(ALLOWED_HOSTS=dev.ALLOWED_HOSTS):
            response = client.get("/api/v1/plumber/smoke/", HTTP_HOST="10.0.2.2:8000")
            assert response.status_code != 400

    def test_development_accepts_configurable_lan_hosts(self, monkeypatch, client):
        """Development settings append comma-separated hosts from ALLOWED_HOSTS."""
        import importlib

        from django.test import override_settings

        monkeypatch.setenv("ALLOWED_HOSTS", "192.168.1.50, 192.168.1.51")
        import config.settings.development as dev

        try:
            importlib.reload(dev)
            assert dev.ALLOWED_HOSTS == [
                "localhost",
                "127.0.0.1",
                "10.0.2.2",
                "192.168.1.50",
                "192.168.1.51",
            ]
            with override_settings(ALLOWED_HOSTS=dev.ALLOWED_HOSTS):
                response = client.get("/api/v1/plumber/smoke/", HTTP_HOST="192.168.1.50:8000")
                assert response.status_code != 400
        finally:
            monkeypatch.delenv("ALLOWED_HOSTS", raising=False)
            importlib.reload(dev)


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
        os.environ["DB_NAME"] = "waterworks"
        os.environ["DB_USER"] = "waterworks"
        os.environ["DB_PASSWORD"] = "test-db-password"  # nosec B105
        os.environ["DB_HOST"] = "localhost"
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
            for key in (
                "DJANGO_SECRET_KEY",
                "ALLOWED_HOSTS",
                "DB_NAME",
                "DB_USER",
                "DB_PASSWORD",
                "DB_HOST",
            ):
                os.environ.pop(key, None)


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
        import config.settings.base as base_settings

        assert (
            base_settings.PASSWORD_HASHERS[0] == "django.contrib.auth.hashers.Argon2PasswordHasher"
        )
        assert settings.PASSWORD_HASHERS[0] == "django.contrib.auth.hashers.MD5PasswordHasher"

    def test_fallback_password_hashers_configured(self, settings):
        assert "django.contrib.auth.hashers.PBKDF2PasswordHasher" in settings.PASSWORD_HASHERS
        assert "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher" in settings.PASSWORD_HASHERS

    def test_simple_jwt_configured_without_hardcoded_secrets(self, settings):
        from datetime import timedelta

        from rest_framework_simplejwt.settings import api_settings

        assert api_settings.ACCESS_TOKEN_LIFETIME == timedelta(minutes=60)
        assert api_settings.REFRESH_TOKEN_LIFETIME == timedelta(days=7)
        assert api_settings.ROTATE_REFRESH_TOKENS is True
        assert api_settings.BLACKLIST_AFTER_ROTATION is True
        assert api_settings.CHECK_REVOKE_TOKEN is True
        assert api_settings.SIGNING_KEY == settings.SECRET_KEY
