# Plumber Mobile API Audit

**Contract version:** 1.0.0
**API boundary:** `/api/v1/`
**Generated artifact:** [`docs/openapi.yaml`](openapi.yaml)
**Audited:** 2026-10-26

This audit records the implementation status of every capability required by the
Meter Reader mobile client. It is the capability record for the verification
tickets (#56–#58) and the closed quality gate (#59).

## Method

Status was determined from the DRF routes, serializers, permissions, services,
and the existing API tests, then cross-checked against the generated OpenAPI
document:

```bash
python manage.py spectacular --file docs/openapi.yaml --validate
```

Status values:

- **Implemented** — the endpoint exists and the observable HTTP behavior is
  covered by tests.
- **Implemented, undocumented** — behavior exists and is covered by tests, but
  the human-readable guide does not yet describe it.
- **Incomplete** — the mobile workflow requires behavior the backend does not
  provide.
- **Deferred** — intentionally outside V1; the mobile client must not depend on
  it.

## Capability audit

| Capability | Endpoint(s) | Status | Evidence | Follow-up |
|---|---|---|---|---|
| JWT authentication | `POST /api/v1/token/`, `POST /api/v1/token/refresh/` | **Implemented** | `test_plumber_auth.py`; OpenAPI `token_create`, `token_refresh_create`, `jwtAuth` bearer scheme with response examples; human guide documents lifetimes, role matrix, 401/403/429 | #56 verified expiry, refresh, role, and throttle behavior |
| Route Assignments | `GET /api/v1/plumber/worklist/`, `GET /api/v1/plumber/worklist/<assignment_id>/` | **Implemented** | `test_worklist.py`; OpenAPI `plumber_worklist_list`, `plumber_worklist_detail` with query parameters, examples, and 400/401/403/404 responses; human guide documents identity, ordering, progress, filters, and admin visibility | #56 completed |
| Route Stops | Embedded in Route Assignment responses | **Implemented** | `test_worklist.py`, `test_assigned_stop_condition.py`; OpenAPI `WorklistAssignment`/`WorklistStop` field descriptions and examples; human guide documents ordering, identity, previous reading, review state, and writability | #56 completed |
| Meter Reading submission | `POST /api/v1/plumber/submission/`, `POST /api/v1/plumber/readings/` | **Implemented** | `test_plumber_submission_api.py`, `test_plumber_idempotency.py`, `test_plumber_to_billing_integration.py`; OpenAPI request/response schemas, JSON request and success examples, and 200/201/400/401/403/409/429 | #57 completed |
| Reading history | `GET /api/v1/plumber/readings/`, `GET /api/v1/plumber/readings/<reading_id>/` | **Implemented** | `test_reading_history.py`; OpenAPI `plumber_readings_list`, `plumber_readings_detail` with documented filters, `ReadingHistory` field descriptions, examples, and 400/401/403/404 responses; human guide documents fields, filters, empty results, and visibility | #58 completed |
| Protected meter images | `GET /api/v1/plumber/readings/<reading_id>/image/` | **Implemented** | `test_meter_image_upload.py`, `test_reading_history.py`, `test_plumber_submission_api.py`; OpenAPI binary response with 401/403/404 and authenticated-request description; human guide documents authorization, missing images, content handling, and the required request pattern | #58 completed |

No capability is currently **Incomplete**. Each endpoint the mobile client needs
already exists; the remaining work is contract verification and human-readable
documentation, not new backend endpoints.

## Quality gate closure (#59)

The release gate is closed for contract version `1.0.0`:

| Gate | Evidence |
|---|---|
| Human guide and schema agree for every mobile operation | `test_human_guide_documents_every_mobile_operation`, `test_every_mobile_operation_has_a_representative_success_response`, `test_submission_response_examples_match_the_response_schema`, `test_guide_examples_match_the_generated_schema`, `test_guide_worklist_and_history_examples_match_schema_components` in `test_api_contract.py` |
| Guide distinguishes staff CSV import from mobile queued submission and promises no mobile batch endpoint | `Reading Ingestion Workflows` in the guide; `test_guide_distinguishes_csv_import_from_mobile_queued_submission`; `test_no_batch_sync_endpoint_introduced` in `test_reading_history.py` |
| Schema generation, validation, and contract tests run in CI | `.github/workflows/contract.yml` regenerates and validates `docs/openapi.yaml`, fails on drift, and runs `test_api_contract.py` |
| CSV-imported readings remain valid without Route Stops or client submission identity | `test_csv_imported_readings_remain_valid_without_route_stop_or_client_identity` plus the existing CSV import regression suite |
| Implementation gaps resolved or explicitly deferred | No capability is incomplete; deferred items are listed below and in the guide's `Deferred Capabilities and Known Limitations` section |

The committed schema, guide, audit, ADRs, and CI job are the handoff artifact for
the separate mobile repository. The guide's `Mobile Repository Handoff Checklist`
lists the client obligations that remain outside this repository.

## Explicitly deferred

- Mobile UI, local queue, durable image storage, and background synchronization
  (separate repository).
- Batch mobile synchronization endpoints. Reading history tests guard that no
  `/api/v1/plumber/readings/batch/` or `/sync/` route appears.
- Reading correction, update, delete, or image-replacement APIs. History remains
  read-only and a rejected reading does not reopen its Route Stop in V1.
- Pagination for worklist and reading-history responses.
- Generated TypeScript clients or SDKs.
- Postman/Insomnia collections as the canonical contract.
- A complete OpenAPI description of every staff/admin workflow. The generated
  document covers the mobile boundary; staff payment endpoints also appear
  because they share `/api/v1/`, but they are not part of the mobile commitment.
- GraphQL, maps, GPS, barcode scanning, push notifications, and payment
  collection on mobile.
- Refresh-token rotation and blacklisting; the refresh token stays valid for its
  full 7-day lifetime.

## Interactive development documentation

Swagger UI and the raw schema are **development-only** routes:

| Route | Purpose |
|---|---|
| `GET /api/v1/docs/` | Swagger UI |
| `GET /api/v1/schema/` | Raw generated schema |

They are registered only when `settings.DEBUG` is true (`config/urls.py`).
Production sets `DEBUG = False`, so both routes return 404 there and cannot be
mistaken for a production contract. The committed `docs/openapi.yaml` is the
machine-readable artifact; Swagger UI is a convenience view over the same
generation code.

## Reproducing the contract

```bash
# Regenerate and validate the committed schema
python manage.py spectacular --file docs/openapi.yaml --validate

# Fail if the committed artifact drifted from the generator
git diff --exit-code -- docs/openapi.yaml

# Contract tests (schema drift, guide coverage, examples, CSV compatibility,
# mobile paths, auth scheme, DEBUG gating)
pytest apps/billing/tests/test_api_contract.py

# Development documentation
python manage.py runserver
# then open http://127.0.0.1:8000/api/v1/docs/
```

`.github/workflows/contract.yml` runs the generation, drift, and contract-test
steps on every push and pull request.
