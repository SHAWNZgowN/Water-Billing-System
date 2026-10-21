"""Contract tests for the generated Plumber mobile API schema.

The committed ``docs/openapi.yaml`` is the machine-readable contract. These
tests fail when the generated schema drifts from that artifact, when the
mobile-required operation boundary loses required metadata, or when the
interactive development documentation leaks outside DEBUG.
"""

import importlib
from pathlib import Path

import pytest
import yaml
from django.conf import settings
from django.test import override_settings
from django.urls import NoReverseMatch, clear_url_caches, reverse
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema

MOBILE_PATHS = {
    "/api/v1/token/",
    "/api/v1/token/refresh/",
    "/api/v1/plumber/worklist/",
    "/api/v1/plumber/worklist/{assignment_id}/",
    "/api/v1/plumber/submission/",
    "/api/v1/plumber/readings/",
    "/api/v1/plumber/readings/{reading_id}/",
    "/api/v1/plumber/readings/{reading_id}/image/",
}


def _generated_schema():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    validate_schema(schema)
    return schema


def test_committed_openapi_schema_matches_generator():
    """docs/openapi.yaml must be regenerated when the API contract changes."""
    committed = yaml.safe_load(
        (Path(settings.BASE_DIR) / "docs" / "openapi.yaml").read_text(encoding="utf-8")
    )
    assert _generated_schema() == committed


def test_schema_covers_mobile_boundary_and_auth():
    schema = _generated_schema()

    assert MOBILE_PATHS <= set(schema["paths"])
    assert schema["info"]["version"] == "1.0.0"
    assert schema["components"]["securitySchemes"]["jwtAuth"] == {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
    }

    for token_path in ("/api/v1/token/", "/api/v1/token/refresh/"):
        assert {"200", "401", "429"} <= set(schema["paths"][token_path]["post"]["responses"])

    submission = schema["paths"]["/api/v1/plumber/submission/"]["post"]
    assert "multipart/form-data" in submission["requestBody"]["content"]
    assert {"200", "201", "400", "401", "403", "409", "429"} <= set(submission["responses"])

    fields = schema["components"]["schemas"]["PlumberReadingSubmissionRequest"]["properties"]
    assert {
        "account_number",
        "meter_serial_number",
        "billing_period",
        "reading_date",
        "current_reading",
        "meter_condition",
        "meter_image",
        "client_submission_id",
    } <= set(fields)

    images = schema["paths"]["/api/v1/plumber/readings/{reading_id}/image/"]["get"]
    assert {"200", "401", "403", "404"} <= set(images["responses"])


def test_swagger_ui_and_schema_available_in_development(client):
    """DEBUG=True exposes the developer docs; pytest-django defaults DEBUG to False."""
    import config.urls

    try:
        with override_settings(DEBUG=True):
            importlib.reload(config.urls)
            clear_url_caches()
            assert client.get(reverse("api-docs")).status_code == 200

            schema_response = client.get(reverse("api-schema"), HTTP_ACCEPT="application/json")
            assert schema_response.status_code == 200
            assert "openapi" in schema_response.json()
    finally:
        importlib.reload(config.urls)
        clear_url_caches()


def test_documentation_routes_are_absent_with_debug_disabled():
    """Production (DEBUG=False) does not expose Swagger UI or the schema route."""
    import config.urls

    try:
        with override_settings(DEBUG=False):
            importlib.reload(config.urls)
            clear_url_caches()
            with pytest.raises(NoReverseMatch):
                reverse("api-docs")
            with pytest.raises(NoReverseMatch):
                reverse("api-schema")
    finally:
        importlib.reload(config.urls)
        clear_url_caches()
