"""Contract tests for the generated Plumber mobile API schema.

The committed ``docs/openapi.yaml`` is the machine-readable contract. These
tests fail when the generated schema drifts from that artifact, when the human
guide and schema examples disagree, when CSV-import compatibility or the mobile
operation boundary regresses, or when the interactive development documentation
leaks outside DEBUG.
"""

import importlib
import io
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from django.conf import settings
from django.test import override_settings
from django.urls import NoReverseMatch, clear_url_caches, reverse
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema
from rest_framework.test import APIClient

from apps.billing.services import ReadingImportService
from apps.billing.tests.factories import (
    MeterFactory,
    SupervisorUserFactory,
    TariffBracketFactory,
    TariffFactory,
    WaterAccountFactory,
)
from apps.billing.views.plumber import SUBMISSION_RESPONSE_BODY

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


def _guide_text():
    return (Path(settings.BASE_DIR) / "docs" / "PLUMBER_API_CONTRACT.md").read_text(
        encoding="utf-8"
    )


def _guide_endpoint_forms(path):
    """Return the literal and Django-style forms of an OpenAPI path."""
    return {
        path,
        path.replace("{reading_id}", "<int:reading_id>").replace(
            "{assignment_id}", "<int:assignment_id>"
        ),
    }


def _json_block_after(marker, text):
    """Parse the first fenced JSON block after a marker in the guide."""
    start = text.index(marker)
    match = re.search(r"```json\n(.*?)\n```", text[start:], re.DOTALL)
    assert match, f"No JSON block after {marker!r}"
    return json.loads(match.group(1))


def test_human_guide_documents_every_mobile_operation():
    """Every operation in the mobile boundary must appear in the human guide."""
    guide = _guide_text()
    schema = _generated_schema()

    for path in sorted(MOBILE_PATHS):
        forms = _guide_endpoint_forms(path)
        for method in schema["paths"][path]:
            assert any(f"{method.upper()} {form}" in guide for form in forms), (
                f"{method.upper()} {path} is missing from the human guide"
            )


def test_every_mobile_operation_has_a_representative_success_response():
    """The published contract must carry an example for each mobile success shape."""
    schema = _generated_schema()

    for path in sorted(MOBILE_PATHS):
        for method, operation in schema["paths"][path].items():
            success_codes = [code for code in operation["responses"] if code.startswith("2")]
            assert success_codes, f"{method.upper()} {path} has no success response"
            content = operation["responses"][success_codes[0]].get("content", {})
            if "application/json" in content:
                assert content["application/json"].get("examples"), (
                    f"{method.upper()} {path} has no success example"
                )
            else:
                assert {"image/jpeg", "image/png"} <= set(content), (
                    f"{method.upper()} {path} is neither a documented JSON success "
                    "nor a documented image response"
                )
            if operation.get("requestBody"):
                request_json = operation["requestBody"]["content"]["application/json"]
                assert request_json.get("examples"), (
                    f"{method.upper()} {path} has no JSON request example"
                )


def test_submission_response_examples_match_the_response_schema():
    """Examples must not invent fields or omit fields the client will receive."""
    schema = _generated_schema()
    response_fields = set(schema["components"]["schemas"]["PlumberReadingResponse"]["properties"])
    for status_code in ("201", "200"):
        examples = _response_examples(
            schema["paths"]["/api/v1/plumber/submission/"]["post"], status_code
        )
        assert examples
        for example in examples.values():
            assert set(example["value"]) == response_fields


@pytest.mark.django_db
def test_published_breakdown_example_keys_match_calculate_charges_output():
    """Nested breakdown keys in every published submission example must be the
    keys Tariff.calculate_charges() actually returns, not invented names.

    The breakdown element schema is a free-form DictField, so the top-level
    example/schema comparison cannot catch drift inside breakdown entries."""
    tariff = TariffFactory()
    TariffBracketFactory(
        tariff=tariff,
        tier_order=1,
        lower_bound=Decimal("0.000"),
        upper_bound=Decimal("10.000"),
        rate=Decimal("15.00"),
    )
    TariffBracketFactory(
        tariff=tariff,
        tier_order=2,
        lower_bound=Decimal("10.000"),
        upper_bound=None,
        rate=Decimal("25.00"),
    )
    actual_keys = {
        frozenset(entry)
        for entry in tariff.calculate_charges(Decimal("15.000"))["breakdown"]
    }

    published_breakdowns = [SUBMISSION_RESPONSE_BODY["breakdown"]]
    schema = yaml.safe_load(
        (Path(settings.BASE_DIR) / "docs" / "openapi.yaml").read_text(encoding="utf-8")
    )
    submission = schema["paths"]["/api/v1/plumber/submission/"]["post"]
    for status_code in ("201", "200"):
        for example in _response_examples(submission, status_code).values():
            published_breakdowns.append(example["value"]["breakdown"])
    published_breakdowns.append(
        _json_block_after(
            "### 1. Success - First Submission (`HTTP 201 Created`)", _guide_text()
        )["breakdown"]
    )

    for breakdown in published_breakdowns:
        for entry in breakdown:
            assert frozenset(entry) in actual_keys, (
                f"Published breakdown entry uses keys {sorted(entry)}; the backend "
                f"only returns {sorted(next(iter(actual_keys)))}"
            )


def test_guide_examples_match_the_generated_schema():
    """The guide's request/response examples must use the published field names."""
    schema = _generated_schema()
    guide = _guide_text()
    request_fields = set(
        schema["components"]["schemas"]["PlumberReadingSubmissionRequest"]["properties"]
    )
    response_fields = set(schema["components"]["schemas"]["PlumberReadingResponse"]["properties"])

    request_example = _json_block_after("Representative JSON request:", guide)
    assert set(request_example) <= request_fields
    assert {
        "account_number",
        "meter_serial_number",
        "billing_period",
        "reading_date",
        "current_reading",
        "client_submission_id",
    } <= set(request_example)

    response_example = _json_block_after(
        "### 1. Success - First Submission (`HTTP 201 Created`)", guide
    )
    assert set(response_example) == response_fields


def test_guide_worklist_and_history_examples_match_schema_components():
    """Guide examples for the list endpoints must use the published object fields."""
    schema = _generated_schema()
    components = schema["components"]["schemas"]
    guide = _guide_text()

    worklist = _json_block_after("### List Route Assignments", guide)
    assert set(worklist[0]) == set(components["WorklistAssignment"]["properties"])
    assert set(worklist[0]["stops"][0]) == set(components["WorklistStop"]["properties"])

    history = _json_block_after("### List submitted readings", guide)
    assert set(history[0]) == set(components["ReadingHistory"]["properties"])


def test_guide_distinguishes_csv_import_from_mobile_queued_submission():
    """CSV import and mobile submission are separate workflows with no batch API."""
    guide = _guide_text()
    lowered = " ".join(guide.lower().split())

    assert "staff-managed csv import" in lowered
    assert "individual mobile queued submission" in lowered
    assert "no mobile batch synchronization endpoint" in lowered
    assert "deferred capabilities" in lowered


def test_schema_has_no_mobile_batch_or_sync_operation():
    """The published contract must not imply a mobile batch synchronization API."""
    schema = _generated_schema()
    assert not [
        path
        for path in schema["paths"]
        if path.startswith("/api/v1/plumber/") and ("/batch/" in path or "/sync/" in path)
    ]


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


def test_submission_contract_documents_validation_authority_and_conflicts():
    schema = _generated_schema()
    submission = schema["paths"]["/api/v1/plumber/submission/"]["post"]
    request_fields = schema["components"]["schemas"]["PlumberReadingSubmissionRequest"][
        "properties"
    ]
    response_fields = schema["components"]["schemas"]["PlumberReadingResponse"]["properties"]

    assert "non-negative" in request_fields["current_reading"]["description"].lower()
    assert "3 decimal" in request_fields["current_reading"]["description"]
    assert "future" in request_fields["reading_date"]["description"]
    assert "5 MiB" in request_fields["meter_image"]["description"]
    assert "Observational Meter Condition" in request_fields["meter_condition"]["description"]
    assert {
        "status",
        "previous_reading",
        "consumption",
        "is_abnormal",
        "tariff",
        "estimated_amount",
        "meter_condition",
        "meter_image",
    } <= set(response_fields)
    assert "server" in response_fields["previous_reading"]["description"].lower()
    assert "server" in response_fields["consumption"]["description"].lower()
    assert "server" in response_fields["estimated_amount"]["description"].lower()
    assert "multipart/form-data" in submission["description"]

    conflict_ref = submission["responses"]["409"]["content"]["application/json"]["schema"]["$ref"]
    conflict = schema["components"]["schemas"][conflict_ref.rsplit("/", 1)[-1]]
    assert {"detail", "code", "client_submission_id"} <= set(conflict["properties"])
    assert conflict["properties"]["code"]["default"] == "idempotency_conflict"
    assert (
        "idempotency_conflict"
        in submission["responses"]["409"]["content"]["application/json"]["examples"][
            "IdempotencyConflict"
        ]["value"]["code"]
    )
    assert submission["responses"]["400"]["content"]["application/json"]["examples"]


def _response_examples(operation, status_code):
    content = operation["responses"][status_code]["content"]["application/json"]
    return content.get("examples", {})


def test_auth_contract_documents_lifetimes_roles_failures_and_throttling():
    schema = _generated_schema()

    obtain = schema["paths"]["/api/v1/token/"]["post"]
    assert "60 minutes" in obtain["description"]
    assert "7 days" in obtain["description"]
    assert "20 requests per minute" in obtain["description"]
    assert {"200", "401", "429"} <= set(obtain["responses"])
    obtain_examples = _response_examples(obtain, "200")
    assert any(
        {"access", "refresh"} <= set(example["value"]) for example in obtain_examples.values()
    )

    invalid_login = _response_examples(obtain, "401")
    assert any(
        "No active account" in example["value"]["detail"] for example in invalid_login.values()
    )

    refresh = schema["paths"]["/api/v1/token/refresh/"]["post"]
    assert "60-minute" in refresh["description"]
    assert "7-day" in refresh["description"]
    assert {"200", "401", "429"} <= set(refresh["responses"])
    refresh_examples = _response_examples(refresh, "200")
    assert any("access" in example["value"] for example in refresh_examples.values())

    auth_error = schema["components"]["schemas"]["AuthenticationError"]
    assert {"detail", "code", "messages"} <= set(auth_error["properties"])


def test_worklist_contract_documents_identity_ordering_state_and_writability():
    schema = _generated_schema()

    listing = schema["paths"]["/api/v1/plumber/worklist/"]["get"]
    assert "ascending ``sequence``" in listing["description"]
    assert {"200", "400", "401", "403"} <= set(listing["responses"])
    assert _response_examples(listing, "400")
    parameter_names = {parameter["name"] for parameter in listing["parameters"]}
    assert {"billing_period", "reader_id", "status"} <= parameter_names

    detail = schema["paths"]["/api/v1/plumber/worklist/{assignment_id}/"]["get"]
    assert {"200", "400", "401", "403", "404"} <= set(detail["responses"])
    assert "404" in detail["description"]

    assignments = schema["components"]["schemas"]["WorklistAssignment"]
    assert {
        "assignment_id",
        "route_id",
        "route_name",
        "route_code",
        "billing_period",
        "status",
        "total_stops",
        "completed_stops",
        "remaining_stops",
        "stops",
    } <= set(assignments["properties"])
    assert "Billing Period" in assignments["properties"]["billing_period"]["description"]

    stop = schema["components"]["schemas"]["WorklistStop"]
    assert {
        "route_stop_id",
        "sequence",
        "account_number",
        "customer_name",
        "address",
        "barangay",
        "account_status",
        "meter_serial_number",
        "meter_is_active",
        "previous_reading",
        "reading_state",
        "is_writable",
    } <= set(stop["properties"])
    assert "ascending" in stop["properties"]["sequence"]["description"]
    assert "active" in stop["properties"]["is_writable"]["description"]
    assert "current-period" in stop["properties"]["is_writable"]["description"]
    assert "approved" in stop["properties"]["previous_reading"]["description"]
    assert "not_started" in stop["properties"]["reading_state"]["description"]

    examples = _response_examples(listing, "200")
    assert examples
    example = next(iter(examples.values()))["value"]
    assert example[0]["route_code"] == "R-007"
    assert [item["sequence"] for item in example[0]["stops"]] == [1, 2]


def test_reading_history_contract_documents_fields_filters_and_visibility():
    schema = _generated_schema()

    listing = schema["paths"]["/api/v1/plumber/readings/"]["get"]
    parameters = {parameter["name"] for parameter in listing["parameters"]}
    assert {"billing_period", "status", "reader_id"} <= parameters
    assert {"200", "400", "401", "403"} <= set(listing["responses"])
    assert _response_examples(listing, "400")
    description = listing["description"]
    assert "only their own readings" in description
    assert "Supervisors and Administrators" in description
    assert "empty JSON array" in description

    detail = schema["paths"]["/api/v1/plumber/readings/{reading_id}/"]["get"]
    assert {"200", "401", "403", "404"} <= set(detail["responses"])
    assert "404" in detail["description"]
    assert "Supervisors and Administrators" in detail["description"]

    history = schema["components"]["schemas"]["ReadingHistory"]["properties"]
    expected_fields = {
        "reading_id",
        "status",
        "account_number",
        "meter_serial_number",
        "billing_period",
        "reading_date",
        "current_reading",
        "previous_reading",
        "consumption",
        "is_abnormal",
        "meter_condition",
        "route_stop_id",
        "remarks",
        "rejection_reason",
        "client_submission_id",
        "is_billable",
        "has_image",
        "image_url",
    }
    assert expected_fields <= set(history)
    assert "Meter Condition" in history["meter_condition"]["description"]
    assert "remarks" in history["remarks"]["description"].lower()
    assert "Review Status" in history["status"]["description"]
    assert "rejected" in history["rejection_reason"]["description"]
    assert "billability" in history["is_billable"]["description"]
    assert "idempotency UUID" in history["client_submission_id"]["description"]
    assert "Bearer" in history["image_url"]["description"]

    examples = _response_examples(listing, "200")
    populated = next(example["value"] for example in examples.values() if example["value"])
    assert {
        "current_reading",
        "meter_condition",
        "remarks",
        "status",
        "rejection_reason",
        "is_billable",
        "client_submission_id",
    } <= set(populated[0])
    assert _response_examples(detail, "200")


def test_image_contract_documents_auth_access_missing_and_content_handling():
    schema = _generated_schema()
    image = schema["paths"]["/api/v1/plumber/readings/{reading_id}/image/"]["get"]

    description = image["description"]
    assert "Authorization: Bearer" in description
    assert "submitting Plumber" in description
    assert "Supervisors" in description and "Administrators" in description
    assert "403" in description and "401" in description
    assert "without an attached image returns 404" in description
    assert "nosniff" in description and "Content-Disposition: inline" in description
    assert "authenticated request" in description
    assert any("jwtAuth" in requirement for requirement in image["security"])
    assert {"200", "401", "403", "404"} <= set(image["responses"])
    assert {"image/jpeg", "image/png"} <= set(image["responses"]["200"]["content"])
    assert image["responses"]["404"]["content"]["application/json"]["examples"]


@pytest.mark.django_db
def test_csv_imported_readings_remain_valid_without_route_stop_or_client_identity():
    """Staff CSV imports stay valid when Route Stop and queue identity are absent."""
    supervisor = SupervisorUserFactory(username="contract_csv_supervisor")
    account = WaterAccountFactory(account_number="ACC-CSV-CONTRACT", status="active")
    meter = MeterFactory(
        account=account,
        serial_number="MTR-CSV-CONTRACT",
        initial_reading=Decimal("10.000"),
        is_active=True,
    )
    csv_payload = (
        "account_number,meter_serial_number,billing_period,reading_date,current_reading,remarks\n"
        f"{account.account_number},{meter.serial_number},2026-01,2026-01-15,25.000,CSV import\n"
    ).encode("utf-8")

    batch = ReadingImportService.preview_import(
        io.BytesIO(csv_payload), "contract_import.csv", supervisor
    )
    reading = ReadingImportService.confirm_import(batch, supervisor)[0]

    assert reading.route_stop_id is None
    assert reading.client_submission_id is None

    api = APIClient()
    api.force_authenticate(user=supervisor)

    listing = api.get(reverse("plumber-readings"), {"billing_period": "2026-01"})
    assert listing.status_code == 200
    entry = next(item for item in listing.json() if item["reading_id"] == reading.pk)
    assert entry["route_stop_id"] is None
    assert entry["client_submission_id"] is None
    assert entry["status"] == "pending"
    assert entry["has_image"] is False
    assert entry["image_url"] is None

    detail = api.get(reverse("plumber-reading-detail", kwargs={"reading_id": reading.pk}))
    assert detail.status_code == 200
    assert detail.json()["route_stop_id"] is None
    assert detail.json()["client_submission_id"] is None


@pytest.mark.django_db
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
