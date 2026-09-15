import os

import pytest


class TestProductionSettings:
    def test_production_requires_secret_key(self):
        """Production settings raise if DJANGO_SECRET_KEY is missing."""
        env_backup = os.environ.pop('DJANGO_SECRET_KEY', None)
        try:
            with pytest.raises(Exception):  # ImproperlyConfigured
                # Re-import production settings to trigger the check
                import importlib

                import config.settings.production as prod
                importlib.reload(prod)
        finally:
            if env_backup:
                os.environ['DJANGO_SECRET_KEY'] = env_backup

    def test_production_has_secure_settings(self):
        """Verify production security flags are set."""
        os.environ['DJANGO_SECRET_KEY'] = 'test-key-for-checking'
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
            assert prod.X_FRAME_OPTIONS == 'DENY'
        finally:
            os.environ.pop('DJANGO_SECRET_KEY', None)


class TestBaseSettings:
    def test_csrf_middleware_enabled(self, settings):
        assert 'django.middleware.csrf.CsrfViewMiddleware' in settings.MIDDLEWARE

    def test_clickjacking_middleware_enabled(self, settings):
        assert 'django.middleware.clickjacking.XFrameOptionsMiddleware' in settings.MIDDLEWARE

    def test_session_auth_in_drf(self, settings):
        auth_classes = settings.REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']
        assert 'rest_framework.authentication.SessionAuthentication' in auth_classes

    def test_drf_default_requires_auth(self, settings):
        perm_classes = settings.REST_FRAMEWORK['DEFAULT_PERMISSION_CLASSES']
        assert 'rest_framework.permissions.IsAuthenticated' in perm_classes

    def test_password_validators_configured(self, settings):
        assert len(settings.AUTH_PASSWORD_VALIDATORS) >= 4
