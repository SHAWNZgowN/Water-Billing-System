import importlib
from datetime import datetime
from datetime import timezone as dt_timezone
from unittest.mock import patch

import pytest
from django.core.exceptions import ImproperlyConfigured

from apps.billing.imports.reading_rows import validate_field_formats
from apps.billing.serializers.reading import PlumberReadingSubmissionSerializer


class TestPHTReadingDateValidation:
    """Verify reading_date evaluates 'today' in Asia/Manila (PHT, UTC+8)."""

    def test_early_morning_pht_same_day_accepted_across_mobile_and_csv(self):
        """At 17:00 UTC (01:00 PHT next day), the PHT date is valid, and PHT+1 is rejected."""
        fixed_utc = datetime(2026, 6, 15, 17, 0, 0, tzinfo=dt_timezone.utc)
        with patch("django.utils.timezone.now", return_value=fixed_utc):
            # Mobile serializer accepts 2026-06-16 (today in PHT) and rejects 2026-06-17
            serializer = PlumberReadingSubmissionSerializer()
            assert str(serializer.validate_reading_date(datetime(2026, 6, 16).date())) == (
                "2026-06-16"
            )
            with pytest.raises(Exception, match="future"):
                serializer.validate_reading_date(datetime(2026, 6, 17).date())

            # CSV import accepts 2026-06-16 (today in PHT) and rejects 2026-06-17
            base_row = {
                "account_number": "ACC-001",
                "meter_serial_number": "MTR-001",
                "billing_period": "2026-06",
                "current_reading": "10.000",
            }
            errors_today, parsed_today, _ = validate_field_formats(
                {**base_row, "reading_date": "2026-06-16"}
            )
            assert errors_today == []
            assert str(parsed_today) == "2026-06-16"

            errors_tomorrow, _, _ = validate_field_formats(
                {**base_row, "reading_date": "2026-06-17"}
            )
            assert "Reading date cannot be in the future." in errors_tomorrow


class TestProductionSettingsHardening:
    """Verify production settings require PostgreSQL, shared cache, proxy/CSRF, and logging."""

    def test_production_settings_require_postgresql_env_vars(self, monkeypatch):
        monkeypatch.setenv("DJANGO_SECRET_KEY", "x" * 60)
        monkeypatch.setenv("ALLOWED_HOSTS", "example.com")
        for var in ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST"):
            monkeypatch.delenv(var, raising=False)

        with pytest.raises(ImproperlyConfigured, match="PostgreSQL"):
            import config.settings.production as prod

            importlib.reload(prod)

    def test_production_settings_configure_postgres_cache_hosts_proxy_and_logging(
        self, monkeypatch
    ):
        monkeypatch.setenv("DJANGO_SECRET_KEY", "x" * 60)
        monkeypatch.setenv("ALLOWED_HOSTS", " api.cortes.gov.ph , , admin.cortes.gov.ph ")
        monkeypatch.setenv("DB_NAME", "waterworks")
        monkeypatch.setenv("DB_USER", "waterworks_user")
        monkeypatch.setenv("DB_PASSWORD", "secret")
        monkeypatch.setenv("DB_HOST", "db.internal")
        monkeypatch.setenv("DB_PORT", "5432")
        monkeypatch.setenv("REDIS_URL", "redis://redis.internal:6379/1")
        monkeypatch.setenv("CSRF_TRUSTED_ORIGINS", "https://api.cortes.gov.ph, ")

        import config.settings.production as prod

        importlib.reload(prod)

        assert prod.ALLOWED_HOSTS == ["api.cortes.gov.ph", "admin.cortes.gov.ph"]
        assert prod.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"
        assert prod.DATABASES["default"]["NAME"] == "waterworks"
        assert prod.CACHES["default"]["BACKEND"] == "django.core.cache.backends.redis.RedisCache"
        assert prod.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")
        assert prod.CSRF_TRUSTED_ORIGINS == ["https://api.cortes.gov.ph"]
        assert prod.LOGGING["handlers"]["console"]["formatter"] == "structured"
