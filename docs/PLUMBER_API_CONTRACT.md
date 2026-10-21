# Plumber Meter-Reading Submission API Contract

## Overview

The Plumber Meter-Reading Submission API provides authenticated, retry-safe endpoints for mobile clients to submit meter readings and receive server-side consumption and billing preview calculations without directly generating official bills.

## API Version and Change Coordination

### Version

- **Current contract version:** `1.0.0`
- **API boundary:** `/api/v1/`
- **Machine-readable contract:** [`docs/openapi.yaml`](openapi.yaml), generated from the DRF views and serializers by `drf-spectacular`
- **Mobile-required surface audit:** [`docs/PLUMBER_MOBILE_API_AUDIT.md`](PLUMBER_MOBILE_API_AUDIT.md)

The URL prefix identifies the major API line; the OpenAPI `info.version` identifies the exact contract revision. The generated schema is authoritative for paths, fields, enums, and status codes. This guide owns the workflow semantics a schema cannot express.

Regenerate and validate the schema whenever a mobile-required endpoint changes:

```bash
python manage.py spectacular --file docs/openapi.yaml --validate
pytest apps/billing/tests/test_api_contract.py
```

### Change-coordination rule

The mobile client lives in a separate repository (ADR 0003). A backend change that affects the mobile contract must land in one linked backend pull request containing the code change, the regenerated `docs/openapi.yaml`, the updated human guide, and the contract tests.

- **Backward-compatible changes** (additive optional request fields, additive response fields, new endpoints, documentation-only fixes): keep the major version, update `info.version` when the schema changes, and note the change in the linked mobile issue.
- **Breaking changes** (removing or renaming a path, field, enum value, or authentication scheme; changing a field type or required status; changing status-code or retry semantics; adding a required request field): require a new contract major version, a linked mobile issue or pull request, and coordinated release ordering. The backend must not deploy the breaking change until the mobile repository has a compatible release, or must keep the previous behavior available through a deprecation window.
- **Enum changes:** adding a value the client does not recognize is treated as breaking unless the mobile client has an explicit unknown-value fallback.
- **Deprecation:** mark the operation or field deprecated in the schema, document the replacement, and keep the old behavior for at least one mobile release before removal.
- **Out-of-band changes** to validation, throttling, idempotency, or permissions are contract changes even when the schema shape does not change; document them in this guide and link the mobile issue.

The interactive Swagger UI at `/api/v1/docs/` exists only while `DEBUG=True` and is not a production contract. Never point the mobile client at a deployment's generated schema; use the committed `docs/openapi.yaml` for the release you target.


## Endpoints

- `POST /api/v1/token/` (JWT obtain access and refresh token pair)
- `POST /api/v1/token/refresh/` (JWT refresh access token)
- `GET /api/v1/plumber/smoke/` (Plumber smoke test / connectivity check)
- `POST /api/v1/plumber/submission/` (Meter reading submission)
- `POST /api/v1/plumber/readings/` (Alias endpoint for submission)
- `GET /api/v1/plumber/readings/<int:reading_id>/image/` (Secure image streaming)

## Authentication, Lifetimes, and Throttling

### JWT Token Lifetimes
- **Access Token Lifetime**: 60 minutes (`timedelta(minutes=60)`)
- **Refresh Token Lifetime**: 7 days (`timedelta(days=7)`)
- **Token Signing**: HMAC SHA-256 (`HS256`) dynamically inheriting `settings.SECRET_KEY`

### Rate Throttling (DRF Built-In)
- **Authentication Endpoints (`/api/v1/token/`, `/api/v1/token/refresh/`)**:
  - Throttle Rate: `20/minute` per client IP (`AuthTokenRateThrottle`)
  - Scope: `auth_token`
  - Mitigates brute-force credential stuffing and token endpoint flooding.
- **Reading Submission Endpoints (`/api/v1/plumber/submission/`, `/api/v1/plumber/readings/`)**:
  - Throttle Rate: `120/hour` per authenticated plumber user (`PlumberSubmissionRateThrottle`)
  - Scope: `plumber_submission`
  - Accommodates realistic V1 field reading workflows (up to 2 readings/minute sustained) while preventing automated flooding or client retry loops.

### RBAC Authorization
- **Authentication Scheme**: JWT (`Bearer <access_token>`)
- **Required Roles**: `Plumber` or `Administrator`
- **Unauthorized (401)**: Missing, malformed, or expired token
- **Forbidden (403)**: Authenticated users without Plumber or Administrator role (e.g., Cashier, Billing Clerk)
- **Too Many Requests (429)**: Requests exceeding configured rate throttles (`Retry-After` header provided)

---

## Request Specification

### Headers
```http
Content-Type: application/json or multipart/form-data
Authorization: Bearer <access_token>
```

### Request Body (JSON or multipart/form-data)

| Field | Type | Required | Description | Example |
|---|---|---|---|---|
| `account_number` | string | Yes | Unique water account number | `"ACC-2026-001"` |
| `meter_serial_number` | string | Yes | Serial number of installed meter | `"MTR-2026-001"` |
| `billing_period` | string | Yes | Format `YYYY-MM` (1-12) | `"2026-01"` |
| `reading_date` | string (date) | Yes | Observation date `YYYY-MM-DD` (cannot be in the future) | `"2026-01-15"` |
| `current_reading` | decimal | Yes | Meter index index value (>= 0.000, >= previous reading) | `"25.000"` |
| `remarks` | string | No | Optional observation notes (default `""`) | `"Clean meter box"` |
| `meter_image` | file | No | Optional meter photo (JPEG or PNG, max 5 MB) | `photo.jpg` |
| `client_submission_id` | UUID | Yes | Client-generated UUID v4 idempotency key | `"c8a74e50-2d7c-48c9-bb2e-33671a5ff634"` |

*Note: The aliases `client_submission_uuid` and `submission_uuid` are also accepted for `client_submission_id`.*

---

## Idempotency and Mobile Queue Retry Contract

Mobile clients must generate a stable `client_submission_id` UUID when queuing a reading submission locally. Upon reconnect or retry after network timeouts, the mobile client sends the exact same payload including the original UUID.

### Semantics

1. **User-Scoped Idempotency**:
   - `client_submission_id` is scoped strictly to the authenticated `submitting_user`.
   - The database enforces a `UniqueConstraint` on `(submitting_user, client_submission_id)`.
   - Different plumbers using the same UUID do not collide, leak information, or discover each other's records.

2. **First Valid Submission (`HTTP 201 Created`)**:
   - Creates exactly one `Pending` `MeterReading` in the database.
   - Persists `client_submission_id` and canonical payload hash on the record.
   - Creates an `AuditLog` entry linked to the submitting user and reading.
   - Returns calculated consumption and estimated amount preview.
   - Response contains `"idempotent_replay": false`.

3. **Deterministic Idempotent Retry (`HTTP 200 OK`)**:
   - When a request is repeated with the same authenticated user, identical UUID, and equivalent payload:
     - Returns `HTTP 200 OK`.
     - Includes header `Idempotent-Replay: true`.
     - Includes `"idempotent_replay": true` in response body.
     - Returns the exact original reading ID and calculation preview.
     - Does NOT create a second `MeterReading` record.

4. **Conflicting Retry (`HTTP 409 Conflict`)**:
   - When a request reuses an existing `client_submission_id` with different reading data (account, meter, period, reading value, reading date, remarks, or different/missing meter image):
     - Returns `HTTP 409 Conflict`.
     - Error code: `"idempotency_conflict"`.
     - The original `MeterReading` record in the database is left completely unchanged.
   - The meter image raw content (SHA-256) is included in the canonical payload hash. Uploading a different image with the same UUID produces a conflict.

5. **Atomic Transaction Guarantees**:
   - Reading creation, idempotency key persistence, meter image storage, and audit logging succeed or fail as a single atomic transaction.
   - If a failure or exception occurs, the transaction rolls back cleanly without reserving the UUID or leaving an orphaned image file in storage.
   - Concurrent requests racing on the same user and UUID are caught by the database constraint and safely resolved to the committed submission.

6. **Account and Billing-Period Uniqueness**:
   - Existing uniqueness rules (`account`, `billing_period`) remain strictly enforced independently of client submission UUIDs.
   - Submitting a different UUID for an already-read account/period yields `HTTP 400 Bad Request`.

---

## Response Formats

### 1. Success - First Submission (`HTTP 201 Created`)

```json
{
  "reading_id": 42,
  "id": 42,
  "status": "pending",
  "account_number": "ACC-2026-001",
  "meter_serial_number": "MTR-2026-001",
  "billing_period": "2026-01",
  "reading_date": "2026-01-15",
  "current_reading": "25.000",
  "previous_reading": "10.000",
  "consumption": "15.000",
  "is_abnormal": false,
  "remarks": "Clean meter box",
  "tariff_id": 1,
  "tariff_version": "Residential 2026-Q1",
  "tariff": {
    "id": 1,
    "name": "Residential 2026-Q1",
    "version": "Residential 2026-Q1",
    "effective_date": "2026-01-01"
  },
  "estimated_amount": "325.00",
  "breakdown": [
    {
      "tier_order": 1,
      "tier_name": "Tier 1",
      "lower_bound": "0.000",
      "upper_bound": "10.000",
      "applicable_volume": "10.000",
      "rate": "15.00",
      "amount": "150.00"
    },
    {
      "tier_order": 2,
      "tier_name": "Tier 2",
      "lower_bound": "10.000",
      "upper_bound": null,
      "applicable_volume": "5.000",
      "rate": "25.00",
      "amount": "125.00"
    }
  ],
  "client_submission_id": "c8a74e50-2d7c-48c9-bb2e-33671a5ff634",
  "idempotent_replay": false,
  "meter_image": "/api/v1/plumber/readings/42/image/"
}
```

> **`meter_image` is a permission-checked endpoint reference, not a media path.**
> The value is the relative URL of `GET /api/v1/plumber/readings/<reading_id>/image/`,
> matching the `image_url` field returned by the worklist and reading-history
> endpoints. It is `null` when no image was attached.
>
> The endpoint requires JWT authentication and returns the image bytes
> (`Content-Type: image/*`, `X-Content-Type-Options: nosniff`). Access is granted to
> the submitting plumber, supervisors, and administrators; other plumbers and
> cashiers receive `403`, anonymous callers receive `401`, and a reading without an
> attached image returns `404`.
>
> Clients must fetch this URL with their bearer token. Do **not** drop it into an
> unauthenticated `<img src>` — that will return `401`.

### 2. Success - Idempotent Replay (`HTTP 200 OK`)

**Headers:**
```http
HTTP/1.1 200 OK
Idempotent-Replay: true
Content-Type: application/json
```

**Body:**
Same structure as above, with `"idempotent_replay": true`.

### 3. Error - Conflicting Submission Reuse (`HTTP 409 Conflict`)

```json
{
  "detail": "A submission with this client_submission_id already exists with different payload data.",
  "code": "idempotency_conflict",
  "client_submission_id": [
    "A submission with this client_submission_id already exists with different payload data."
  ]
}
```

### 4. Error - Domain Validation (`HTTP 400 Bad Request`)

```json
{
  "billing_period": [
    "Reading for account 'ACC-2026-001' and period '2026-01' already exists."
  ]
}
```

### 5. Error - Unauthorized (`HTTP 401 Unauthorized`)

```json
{
  "detail": "Given token not valid for any token type",
  "code": "token_not_valid",
  "messages": [
    {
      "token_class": "AccessToken",
      "token_type": "access",
      "message": "Token is invalid or expired"
    }
  ]
}
```

### 6. Error - Forbidden (`HTTP 403 Forbidden`)

```json
{
  "detail": "You do not have permission to perform this action."
}
```

### 7. Error - Rate Throttled (`HTTP 429 Too Many Requests`)

**Headers:**
```http
HTTP/1.1 429 Too Many Requests
Content-Type: application/json
Retry-After: 42
```

**Body:**
```json
{
  "detail": "Request was throttled. Expected available in 42 seconds."
}
```

---

## Secure Image Retrieval Endpoint

### Endpoint
`GET /api/v1/plumber/readings/<int:reading_id>/image/`

### Authorization Rules
- **Submitting Plumber**: Permitted to stream and view their own uploaded meter reading images.
- **Supervisor & Administrator**: Permitted to stream and view any meter reading image for review and auditing.
- **Other Plumbers**: `HTTP 403 Forbidden` (strictly prevents cross-account data leakage / IDOR).
- **Cashiers / Unauthorized Roles**: `HTTP 403 Forbidden`.
- **Unauthenticated**: `HTTP 401 Unauthorized`.

### Security Features
- Serves images with header `X-Content-Type-Options: nosniff`.
- Serves images with header `Content-Disposition: inline`.
- Returns `HTTP 404 Not Found` if the reading does not have an attached image.

---

## Verification and Quality Gate Commands

Run the following commands to execute and verify the quality and security gates:

```bash
# 1. Code Quality & Formatting
ruff check .
ruff format --check .

# 2. Django Model & Migration Checks
python manage.py makemigrations --check --dry-run
python manage.py check

# 3. Full Test Suite & Coverage
pytest --cov=apps --cov-report=term-missing

# 4. Security Scans
bandit -r apps config -x "*/tests/*"
pip-audit -r requirements.txt

# 5. Production Deployment Readiness Check
python manage.py check --deploy --settings=config.settings.production
```
