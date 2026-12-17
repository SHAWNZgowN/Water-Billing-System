# Plumber Mobile API Contract

## Overview

The Plumber mobile API provides authenticated, retry-safe endpoints for the Meter Reader client: JWT session handling, assigned Route Assignment worklists with ordered Route Stops, individual Meter Reading submission with server-side consumption and billing previews, reading history, and permission-checked meter images. Mobile submission never creates an official bill directly.

## Reading Ingestion Workflows

Two reading-ingestion paths coexist. They create the same kind of pending Meter
Reading and enter the same supervisor review workflow, but they are not the same
synchronization mechanism.

### Staff-managed CSV import (not a mobile endpoint)

- A Supervisor or Administrator uploads a route CSV through the staff Django
  admin (`Reading Import Batches`). The batch is previewed, row-level validated,
  explicitly confirmed, and audited. This workflow remains available as the
  staff-managed and fallback offline path.
- CSV confirmation creates Pending Meter Readings attributed to the uploader.
  Imported records may have **no Route Stop**, **no `client_submission_id`**, no
  attached image, and the default Meter Condition. These records remain valid
  under this contract: `route_stop_id` and `client_submission_id` are `null`,
  `has_image` is `false`, and `image_url` is `null`.
- CSV import does not use the mobile retry protocol and is not represented by
  any `/api/v1/plumber/` operation.

### Individual mobile queued submission

- The mobile client submits **one observation per request** to
  `POST /api/v1/plumber/submission/` (or the `POST /api/v1/plumber/readings/`
  alias) with a stable `client_submission_id`. A queued observation is retried
  with the exact same payload and UUID.
- There is **no mobile batch synchronization endpoint**. No `/batch/` or
  `/sync/` route is part of this contract, and the mobile client must not depend
  on one. Offline safety comes from individual idempotent submissions.
- CSV upload and mobile submission must not be described as the same
  synchronization workflow, and the mobile client must not upload CSV files.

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
- `POST /api/v1/token/refresh/` (JWT refresh access token with refresh rotation)
- `POST /api/v1/token/blacklist/` (JWT refresh token revocation / logout)
- `GET /api/v1/plumber/smoke/` (Plumber smoke test / connectivity check)
- `GET /api/v1/plumber/worklist/` (Assigned Route Assignment worklist)
- `GET /api/v1/plumber/worklist/<int:assignment_id>/` (Route Assignment detail)
- `POST /api/v1/plumber/submission/` (Meter reading submission)
- `POST /api/v1/plumber/readings/` (Alias endpoint for submission)
- `GET /api/v1/plumber/readings/` (Reading history)
- `GET /api/v1/plumber/readings/<int:reading_id>/` (Reading detail)
- `GET /api/v1/plumber/readings/<int:reading_id>/image/` (Secure image streaming)

## Authentication and Session Lifecycle

### Obtain a token pair

`POST /api/v1/token/`

```json
{
  "username": "reader.maria",
  "password": "correct horse battery staple"
}
```

A valid active account receives:

```json
{
  "access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ0b2tlbl90eXBlIjoiYWNjZXNzIiwiZXhwIjoxNzc4NzI4MDAwfQ.signature",
  "refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ0b2tlbl90eXBlIjoicmVmcmVzaCIsImV4cCI6MTc3OTMyMjAwMH0.signature"
}
```

The token endpoint is not role-restricted: any active account may authenticate.
Authorization is enforced by each mobile endpoint. Inactive accounts and unknown
credentials both return `401` with the same body, so the client must not use the
response to discover whether a username exists.

### Token lifetimes and refresh

| Token | Lifetime | Use |
|---|---|---|
| Access | 60 minutes | Send as `Authorization: Bearer <access>` on every protected request. |
| Refresh | 7 days | Exchange at `POST /api/v1/token/refresh/` for a new access token. |

- Tokens are signed with HMAC SHA-256 (`HS256`) using the server's `SECRET_KEY`.
- Refresh rotation and refresh blacklisting are enabled. A refresh response
  contains both a new `access` token and a new `refresh` token, and the prior
  refresh token is blacklisted immediately.
- Password/credential changes immediately revoke all existing access and refresh
  tokens (`CHECK_REVOKE_TOKEN`). Device sessions can also be invalidated
  explicitly by posting the refresh token to `POST /api/v1/token/blacklist/`.
- On a `401` from a protected endpoint, refresh the access token once. If the
  refresh request also returns `401`, discard both tokens and send the user back
  to login. Do not retry a rejected refresh token.
- The mobile client must store tokens in platform secure storage, never in
  source, logs, analytics, or unencrypted preference storage.

`POST /api/v1/token/refresh/`

```json
{
  "refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ0b2tlbl90eXBlIjoicmVmcmVzaCIsImV4cCI6MTc3OTMyMjAwMH0.signature"
}
```

```json
{
  "access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ0b2tlbl90eXBlIjoiYWNjZXNzIiwiZXhwIjoxNzc4NzMyMDAwfQ.signature"
}
```

### Authentication failures

**Rejected access token on a protected endpoint (`401 Unauthorized`)**

```http
HTTP/1.1 401 Unauthorized
WWW-Authenticate: Bearer realm="api"
Content-Type: application/json
```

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

**Missing credentials on a protected endpoint (`401 Unauthorized`)**

```http
HTTP/1.1 401 Unauthorized
WWW-Authenticate: Bearer realm="api"
Content-Type: application/json
```

```json
{
  "detail": "Authentication credentials were not provided."
}
```

**Invalid login (`401 Unauthorized`)**

```json
{
  "detail": "No active account found with the given credentials"
}
```

**Invalid or expired refresh token (`401 Unauthorized`)**

An expired token returns `Token is expired`; a malformed or incorrectly signed
token returns `Token is invalid`. Both use the same shape:

```json
{
  "detail": "Token is expired"
}
```

**Authenticated but not permitted (`403 Forbidden`)**

```json
{
  "detail": "You do not have permission to perform this action."
}
```

A `403` is not an expired session. Do not refresh or retry it; show the access
explanation and keep the user on the current screen.

### Role permission matrix

The backend role names are `Plumber` (the Meter Reader role), `Supervisor`,
`Administrator`, `Billing Clerk`, and `Cashier`.

| Capability | Plumber | Supervisor | Administrator | Cashier / other staff | Anonymous |
|---|---|---|---|---|---|
| Token obtain / refresh | Any active account | Any active account | Any active account | Any active account | Allowed (valid credentials) |
| Worklist list / detail | Own active assignments | `403` | Active assignments by default; any detail for support | `403` | `401` |
| Reading submission | Own assigned Route Stops | `403` | Support submission | `403` | `401` |
| Reading history / detail | Own submissions | All submissions (read-only) | All submissions | `403` | `401` |
| Meter image | Submitting Plumber only | Any reading | Any reading | `403` | `401` |
| Plumber smoke test | `200` | `403` | `200` | `403` | `401` |

A Plumber asking for another reader's assignment receives `404`, not `403`, so
the response does not confirm that a foreign record exists. The same rule applies
to reading history and detail: another reader's record is `404` for a Meter
Reader. Supervisors and Administrators may read any submitted reading read-only
for support and audit. Route Assignment worklist visibility remains
Administrator-only for support; Supervisors manage Routes and assignments
through the staff administration surface instead of the mobile worklist.

### Rate throttling

| Scope | Endpoints | Limit | Key |
|---|---|---|---|
| `auth_token` | `/api/v1/token/`, `/api/v1/token/refresh/` | 20 requests/minute | Client IP |
| `plumber_submission` | Submission endpoints | 120 requests/hour | Authenticated user |

Reading-history `GET` requests do not consume the submission budget. Worklist
requests have no additional throttle beyond the endpoint's authentication.

Throttled responses include `Retry-After`:

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 42
Content-Type: application/json
```

```json
{
  "detail": "Request was throttled. Expected available in 42 seconds."
}
```

The client must wait at least the indicated number of seconds, then retry a
safe request. For submission, reuse the original `client_submission_id` so a
throttled retry cannot create a duplicate reading.

---

## Route Assignment Worklist

The worklist is the Meter Reader's field queue. It exposes only the caller's
active Route Assignments, each with its active Route Stops in server-defined
visit order. The worklist never exposes another reader's assignment.

### List Route Assignments

`GET /api/v1/plumber/worklist/`

| Query parameter | Applies to | Description |
|---|---|---|
| `billing_period` | All callers | Exact Billing Period in `YYYY-MM` format. Invalid values return `400`. |
| `reader_id` | Administrators only | Filter by Meter Reader user ID. Ignored for Plumbers. |
| `status` | Administrators only | `active`, `completed`, or `cancelled`. Administrators default to `active`; invalid values return `400`. For Plumbers, valid values do not change the result (they always receive active assignments), but invalid values still return `400`. |
| `limit` | All callers | Optional page size (`1`–`200`, default `50`). Invalid values return `400`. |
| `offset` | All callers | Optional zero-based pagination offset (default `0`). Invalid values return `400`. |

Assignments are ordered by newest Billing Period first, then Route name.
Responses remain a v1-compatible JSON array bounded by `limit`/`offset`, with
`X-Total-Count`, `X-Limit`, and `X-Offset` response headers.

```json
[
  {
    "assignment_id": 42,
    "route_id": 7,
    "route_name": "Poblacion North",
    "route_code": "R-007",
    "billing_period": "2026-01",
    "status": "active",
    "total_stops": 2,
    "completed_stops": 1,
    "remaining_stops": 1,
    "stops": [
      {
        "route_stop_id": 101,
        "sequence": 1,
        "account_number": "ACC-2026-001",
        "customer_name": "Maria Santos",
        "address": "12 Rizal Street",
        "barangay": "Poblacion",
        "account_status": "active",
        "meter_serial_number": "MTR-2026-001",
        "meter_initial_reading": "100.000",
        "meter_is_active": true,
        "is_writable": false,
        "previous_reading": "110.000",
        "reading_state": "pending",
        "reading_id": 555,
        "current_reading": "120.500",
        "consumption": "10.500",
        "is_abnormal": false,
        "meter_condition": "normal",
        "has_image": true,
        "image_url": "/api/v1/plumber/readings/555/image/"
      },
      {
        "route_stop_id": 102,
        "sequence": 2,
        "account_number": "ACC-2026-002",
        "customer_name": "Jose Cruz",
        "address": "48 Mabini Street",
        "barangay": "Poblacion",
        "account_status": "active",
        "meter_serial_number": "MTR-2026-002",
        "meter_initial_reading": "40.000",
        "meter_is_active": true,
        "is_writable": true,
        "previous_reading": "145.000",
        "reading_state": "not_started",
        "reading_id": null,
        "current_reading": null,
        "consumption": null,
        "is_abnormal": false,
        "meter_condition": null,
        "has_image": false,
        "image_url": null
      }
    ]
  }
]
```

### Route Assignment fields

| Field | Type | Meaning |
|---|---|---|
| `assignment_id` | integer | Route Assignment identity. Use it for the detail endpoint. |
| `route_id` | integer | Route identity. |
| `route_name` | string | Human-readable Route name. |
| `route_code` | string | Stable short Route code. Display it with `route_name`; never treat it as a second assignment identity. |
| `billing_period` | string | Billing Period in `YYYY-MM` format. |
| `status` | string | `active`, `completed`, or `cancelled`. Plumbers only receive `active`. |
| `total_stops` | integer | Count of active Route Stops in the Route. |
| `completed_stops` | integer | Active stops with a current-period Meter Reading in any review state. |
| `remaining_stops` | integer | `total_stops - completed_stops`. |
| `stops` | array | Active Route Stops ordered by ascending `sequence`. |

Progress is based on the existence of a current-period Meter Reading, not on
approval. A `pending`, `held`, `approved`, or `rejected` stop counts as
completed because the reading has been submitted.

### Retrieve one Route Assignment

`GET /api/v1/plumber/worklist/<assignment_id>/`

- Plumbers may retrieve only their own `active` assignment. A foreign,
  completed, cancelled, or nonexistent assignment returns `404`.
- Administrators may retrieve any assignment for support, including completed
  and cancelled assignments.
- Supervisors, Cashiers, and other authenticated roles receive `403`;
  anonymous callers receive `401`.
- The optional `billing_period` query parameter acts as a guard. A valid but
  mismatched period returns `404`; an invalid period format returns `400`.

### Route Stop fields

| Field | Type | Meaning |
|---|---|---|
| `route_stop_id` | integer | Route Stop identity for this account/meter visit. |
| `sequence` | integer | Server-defined visit order within the Route, ascending from 1. |
| `account_number` | string | Water Account number to submit with the reading. |
| `customer_name` | string | Customer full name responsible for the account. |
| `address` | string | Service location street address. |
| `barangay` | string | Service location barangay. |
| `account_status` | string | Water Account status, for example `active`, `pending`, or `closed`. |
| `meter_serial_number` | string | Installed Meter serial number to submit with the reading. |
| `meter_initial_reading` | decimal string | Meter installation reading. |
| `meter_is_active` | boolean | Whether the installed Meter is active. |
| `is_writable` | boolean | `true` only when the account and meter are active and no current-period reading exists. |
| `previous_reading` | decimal string | Previous applicable reading used by the backend for validation. |
| `reading_state` | string | `not_started`, `pending`, `held`, `approved`, or `rejected`. |
| `reading_id` | integer or null | Current-period Meter Reading identity, or `null` when `not_started`. |
| `current_reading` | decimal string or null | Submitted meter index for the current period. |
| `consumption` | decimal string or null | Server-calculated consumption for the current reading. |
| `is_abnormal` | boolean | Server-calculated abnormal-consumption flag. |
| `meter_condition` | string or null | Submitted Meter Condition, or `null` when `not_started`. |
| `has_image` | boolean | Whether the current-period reading has an attached image. |
| `image_url` | string or null | Permission-checked image endpoint path; fetch it with the Bearer token. |

### Ordering and writability rules

- Only active Route Stops are returned. Inactive stops are omitted from `stops`
  and from `total_stops`.
- Stops are always ordered by ascending `sequence`. The backend defines this
  order; clients must not sort by account number, address, or reading state.
- `is_writable` is `true` only when `account_status == "active"`,
  `meter_is_active == true`, and `reading_state == "not_started"`. Treat any
  other combination as read-only, even if one individual field looks usable.
- A rejected reading does not reopen the stop for another submission in V1, and
  no correction endpoint exists yet. The current-period record remains unique;
  a correction workflow is a follow-up, not part of V1.
- `previous_reading` comes from the submitted reading when one exists. For a
  `not_started` stop it is the most recent approved reading for the same account
  and meter with a Billing Period before the assignment period, or the meter's
  initial reading when no approved reading exists.
- `is_abnormal`, `consumption`, and all tariff previews are server-authoritative.
  The mobile client must display them, not recompute them.

### Worklist errors

| Status | Meaning | Example body |
|---|---|---|
| `400` | Invalid `billing_period` format, `status`, or `reader_id`. | `{"detail": "Invalid billing period format '2026-13'. Expected YYYY-MM."}` |
| `401` | Missing, malformed, or expired access token. | See [Authentication failures](#authentication-failures). |
| `403` | Authenticated role is not Plumber or Administrator. | `{"detail": "You do not have permission to perform this action."}` |
| `404` | Assignment does not exist, is foreign, inactive, completed/cancelled for a Plumber, or fails the period guard. | `{"detail": "Not found."}` |

---

## Request Specification

### Headers
```http
Content-Type: application/json, multipart/form-data, or application/x-www-form-urlencoded
Authorization: Bearer <access_token>
```

### Request Body (JSON, multipart/form-data, or form-urlencoded)

| Field | Type | Required | Description | Example |
|---|---|---|---|---|
| `account_number` | string | Yes | Unique water account number | `"ACC-2026-001"` |
| `meter_serial_number` | string | Yes | Serial number of installed meter | `"MTR-2026-001"` |
| `billing_period` | string | Yes | Format `YYYY-MM` (1-12) | `"2026-01"` |
| `reading_date` | string (date) | Yes | Observation date `YYYY-MM-DD` (cannot be in the future) | `"2026-01-15"` |
| `current_reading` | decimal | Yes | Meter index value (>= 0.000, >= previous reading) | `"25.000"` |
| `remarks` | string | No | Optional observation notes (default `""`) | `"Clean meter box"` |
| `meter_condition` | enum | No | Observational condition: `normal`, `damaged`, `leaking`, `inaccessible`, `suspected_tampering`, or `other` (default `normal`) | `"normal"` |
| `meter_image` | file | No | Optional meter photo (JPEG or PNG, max 5 MiB) | `photo.jpg` |
| `client_submission_id` | UUID | Yes | Client-generated UUID v4 idempotency key | `"c8a74e50-2d7c-48c9-bb2e-33671a5ff634"` |

*Note: The aliases `client_submission_uuid` and `submission_uuid` are also accepted for `client_submission_id`.*

Representative JSON request:

```json
{
  "account_number": "ACC-2026-001",
  "meter_serial_number": "MTR-2026-001",
  "billing_period": "2026-01",
  "reading_date": "2026-01-15",
  "current_reading": "25.000",
  "remarks": "Clean meter box",
  "meter_condition": "normal",
  "client_submission_id": "c8a74e50-2d7c-48c9-bb2e-33671a5ff634"
}
```

The same observation as `multipart/form-data` (image optional):

```http
POST /api/v1/plumber/submission/ HTTP/1.1
Authorization: Bearer <access_token>
Content-Type: multipart/form-data; boundary=----plumber

------plumber
Content-Disposition: form-data; name="account_number"

ACC-2026-001
------plumber
Content-Disposition: form-data; name="meter_serial_number"

MTR-2026-001
------plumber
Content-Disposition: form-data; name="billing_period"

2026-01
------plumber
Content-Disposition: form-data; name="reading_date"

2026-01-15
------plumber
Content-Disposition: form-data; name="current_reading"

25.000
------plumber
Content-Disposition: form-data; name="meter_condition"

normal
------plumber
Content-Disposition: form-data; name="client_submission_id"

c8a74e50-2d7c-48c9-bb2e-33671a5ff634
------plumber
Content-Disposition: form-data; name="meter_image"; filename="meter.jpg"
Content-Type: image/jpeg

<JPEG bytes>
------plumber--
```

The numeric contract is `current_reading >= 0.000` with no more than three
fractional digits and no more than ten total digits. The upload limit is 5 MiB
(5,242,880 bytes); oversize, corrupt, unsupported, or extension/content-mismatch
images return a field-specific `400` error. The server does not return `413` for
this endpoint.

### Server-authoritative result and review state

The response is a preview of the server's persisted observation. The mobile client
must not calculate or replace these values:

- `previous_reading` is the latest applicable Approved reading, or the meter's
  initial reading when no Approved reading exists.
- `consumption` is `current_reading - previous_reading`, calculated by the backend.
- `is_abnormal` is calculated from the configured backend threshold.
- `tariff`, `estimated_amount`, and `breakdown` are the backend's tariff preview;
  submission never creates an official Bill. `estimated_amount` equals the tariff
  base charge plus the sum of `breakdown[].amount` — in the example below, the
  50.00 base charge plus 150.00 + 125.00 = 325.00. Each `breakdown` entry carries
  the sequential 1-based `tier` index (brackets have no name in the API; the
  bracket identity lives in the tariff configuration, not in this response),
  the bracket's `lower_bound`/`upper_bound` and `rate`, the `consumption`
  quantity billed in that bracket, and that bracket's `amount`.
- `status` is the Reading Review Status. A first submission is `pending` and enters
  the existing supervisor workflow; `held`, `approved`, and `rejected` are later
  server decisions.
- `meter_condition` is field observation only and does not itself change review
  status, abnormal status, or billability. `is_billable` and `rejection_reason`
  are server-authoritative outcome fields on the reading history/detail contract;
  clients must display them rather than infer them from `status` or `is_abnormal`.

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

### Retry decision table

Retry decisions are based on the transport result and response status. Every retry
of a possibly accepted observation must reuse the exact original payload and
`client_submission_id`.

| Result | Queue action | Reason |
|---|---|---|
| No HTTP response: timeout, connection reset, or equivalent network failure | Retry with bounded backoff | The server may have processed the request; the stable UUID makes the retry safe. |
| `429 Too Many Requests` | Wait for `Retry-After`, then retry | The request is valid but temporarily rate-limited. |
| `500`, `502`, `503`, or `504` | Retry with bounded exponential backoff | Treat as temporary server failure; retry the exact payload because processing may have completed before the response failed. |
| `400 Bad Request` | Do not retry unchanged | Fix validation/domain data first, including date, period, precision, assignment, duplicate period, or image errors. |
| `401 Unauthorized` | Refresh/re-authenticate, then retry only after obtaining valid credentials | The access credential is missing, invalid, or expired. A rejected refresh token requires login. |
| `403 Forbidden` | Do not retry automatically | The authenticated user lacks the required role or assigned Route Stop access. |
| `409 Conflict` | Do not retry unchanged; surface a durable queue conflict | The UUID is already tied to different payload data. Never overwrite the original observation. |

---

## Response Formats

### 1. Success - First Submission (`HTTP 201 Created`)

```json
{
  "reading_id": 42,
  "status": "pending",
  "account_number": "ACC-2026-001",
  "meter_serial_number": "MTR-2026-001",
  "billing_period": "2026-01",
  "reading_date": "2026-01-15",
  "current_reading": "25.000",
  "previous_reading": "10.000",
  "consumption": "15.000",
  "is_abnormal": false,
  "meter_condition": "normal",
  "route_stop_id": 101,
  "remarks": "Clean meter box",
  "tariff": {
    "id": 1,
    "name": "Residential 2026-Q1",
    "version": "Residential 2026-Q1",
    "effective_date": "2026-01-01"
  },
  "estimated_amount": "325.00",
  "breakdown": [
    {
      "tier": 1,
      "lower_bound": "0.000",
      "upper_bound": "10.000",
      "rate": "15.00",
      "consumption": "10.000",
      "amount": "150.00"
    },
    {
      "tier": 2,
      "lower_bound": "10.000",
      "upper_bound": null,
      "rate": "25.00",
      "consumption": "5.000",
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

All submission validation failures use `400` with field names mapped to message
lists. Representative mappings are:

| Field | Rejection rules |
|---|---|
| `billing_period` | Missing or not strict `YYYY-MM` with month `01`–`12`; missing tariff; duplicate account/period. |
| `reading_date` | Missing, malformed, or later than the server's current date. |
| `current_reading` | Missing, negative, more than three fractional digits, more than ten total digits, or below the server-selected previous reading. |
| `meter_condition` | Not one of the documented enum values. |
| `meter_image` | Empty, larger than 5 MiB, corrupt, unsupported, or extension/content mismatch. |
| `account_number` / `meter_serial_number` | Unknown, mismatched, or inactive returns `400`; not writable by the caller's assigned Route Stop returns `403`. |

These are non-retryable until the payload or user context is corrected. The
OpenAPI `400` response includes examples for precision, duplicate-period, and
image-upload failures.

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

## Reading History and Review Outcomes

Reading history is the Meter Reader's record of what reached the backend. It is
read-only: corrections and deletions are not part of V1. Use it to confirm the
server outcome of queued submissions, not to recompute billing values.

### List submitted readings

`GET /api/v1/plumber/readings/`

| Query parameter | Applies to | Description |
|---|---|---|
| `billing_period` | All callers | Exact Billing Period in `YYYY-MM` format. Invalid values return `400`. |
| `status` | All callers | Exact Reading Review Status: `pending`, `held`, `approved`, or `rejected`. Invalid values return `400`. |
| `reader_id` | Supervisors and Administrators | Filter by submitting Meter Reader user ID. Ignored for Meter Readers. |
| `limit` | All callers | Optional page size (`1`–`200`, default `100`). Invalid values return `400`. |
| `offset` | All callers | Optional zero-based pagination offset (default `0`). Invalid values return `400`. |

Filters combine with AND. A valid filter that matches nothing returns an empty
JSON array `[]`, not `404`. Responses remain a v1-compatible JSON array bounded
by `limit`/`offset`, with `X-Total-Count`, `X-Limit`, and `X-Offset` response
headers. Results are ordered by newest `reading_date` first, then Water Account
number.

### Visibility rules

| Caller | List | Detail | Notes |
|---|---|---|---|
| Meter Reader (`Plumber`) | Own submitted readings | Own reading | Another reader's record is `404`; `reader_id` is ignored, never honoured. |
| Supervisor | All readings (read-only) | Any reading | Support and audit visibility. Optional `reader_id` narrows the list. |
| Administrator | All readings | Any reading | Support and audit visibility. Optional `reader_id` narrows the list. |
| Cashier / Billing Clerk / other staff | `403` | `403` | Not part of the mobile Meter Reader surface. |
| Anonymous | `401` | `401` | No token, or an invalid/expired token. |

A Meter Reader cannot widen their scope with `reader_id`, guessed reading IDs, or
an image URL. Reading history and detail hide foreign records with `404` so their
existence is not confirmed, while image access to a foreign reading is refused
explicitly with `403` so the client can show an authorization message instead of
"no image".

### Retrieve one reading

`GET /api/v1/plumber/readings/<reading_id>/`

Returns the same object shape as one list entry. A nonexistent reading and a
reading that is not visible to the caller both return `404` with
`{"detail": "Not found."}`. `PUT`, `PATCH`, and `DELETE` return `405`; history is
read-only.

### Reading history fields

Every list entry and the detail response use the same shape:

| Field | Type | Meaning |
|---|---|---|
| `reading_id` | integer | Server-assigned Meter Reading identity. Use it for the detail and image endpoints. |
| `status` | string | Reading Review Status decided by the backend: `pending`, `held`, `approved`, or `rejected`. |
| `account_number` | string | Water Account number of the submitted observation. |
| `meter_serial_number` | string | Meter serial number of the submitted observation. |
| `billing_period` | string | Billing Period in `YYYY-MM` format. |
| `reading_date` | string (date) | Field observation date in `YYYY-MM-DD` format. |
| `current_reading` | decimal string | Meter index submitted by the Meter Reader. |
| `previous_reading` | decimal string | Server-selected previous applicable reading. Client must display, not recompute. |
| `consumption` | decimal string | Server-calculated `current_reading - previous_reading`. |
| `is_abnormal` | boolean | Server-calculated abnormal-consumption flag. |
| `meter_condition` | string | Submitted observational Meter Condition: `normal`, `damaged`, `leaking`, `inaccessible`, `suspected_tampering`, or `other`. |
| `route_stop_id` | integer or null | Route Stop recorded for the observation; `null` for staff CSV-imported readings. |
| `remarks` | string | Optional remarks submitted with the observation; `""` when none. |
| `rejection_reason` | string | Reviewer reason when `status` is `rejected`; `""` otherwise. |
| `client_submission_id` | UUID string or null | Client-generated idempotency UUID scoped to the submitting user; `null` for staff CSV-imported readings. |
| `is_billable` | boolean | Server-authoritative billability: `true` only for an approved reading eligible for billing. |
| `has_image` | boolean | Whether a meter image is attached. |
| `image_url` | string or null | Permission-checked image endpoint path to fetch with the Bearer token; `null` when no image exists. Never a public media URL. |

`meter_condition` is field observation only. It does not change `status`,
`is_abnormal`, or `is_billable`. `status`, `is_billable`, and
`rejection_reason` are server decisions: display them rather than deriving them
from submitted values.

```json
[
  {
    "reading_id": 555,
    "status": "pending",
    "account_number": "ACC-2026-001",
    "meter_serial_number": "MTR-2026-001",
    "billing_period": "2026-01",
    "reading_date": "2026-01-15",
    "current_reading": "120.500",
    "previous_reading": "110.000",
    "consumption": "10.500",
    "is_abnormal": false,
    "meter_condition": "normal",
    "route_stop_id": 101,
    "remarks": "Meter clear and readable",
    "rejection_reason": "",
    "client_submission_id": "c8a74e50-2d7c-48c9-bb2e-33671a5ff634",
    "is_billable": false,
    "has_image": true,
    "image_url": "/api/v1/plumber/readings/555/image/"
  }
]
```

A filter with no matches returns `[]`:

```json
[]
```

### Reading history errors

| Status | Meaning | Example body |
|---|---|---|
| `400` | Invalid `billing_period`, `status`, or `reader_id`. | `{"detail": "Invalid billing period format '2026-13'. Expected YYYY-MM."}` |
| `401` | Missing, malformed, or expired access token. | See [Authentication failures](#authentication-failures). |
| `403` | Authenticated role is not a Meter Reader, Supervisor, or Administrator. | `{"detail": "You do not have permission to perform this action."}` |
| `404` | Detail record does not exist or is foreign to a Meter Reader. | `{"detail": "Not found."}` |

---

## Secure Image Retrieval Endpoint

### Endpoint

`GET /api/v1/plumber/readings/<int:reading_id>/image/`

Images are evidence attached to a reading. The endpoint is the only supported
way to retrieve them. Never use a raw storage or `/media/` path: such a path is
not part of the contract and may be unavailable or unprotected.

### Authentication is required

Every request must carry the access token:

```http
GET /api/v1/plumber/readings/555/image/ HTTP/1.1
Host: example.test
Authorization: Bearer <access_token>
```

The URL does not accept a token in the query string, and it is not a public
media URL. Do not pass `image_url` directly to an unauthenticated `<img src>` or
equivalent component: that request omits the bearer token and returns `401`.

Fetch the bytes through an authenticated request, then hand the local blob/file
to the UI. For example:

```js
const response = await fetch(`${baseUrl}${reading.image_url}`, {
  headers: { Authorization: `Bearer ${accessToken}` },
});
if (response.status === 401) {
  // Refresh once, or re-authenticate.
} else if (response.status === 403) {
  // Not permitted (for example, another reader's reading). Show an
  // authorization message; do not retry.
} else if (response.status === 404) {
  // The reading or its image does not exist. Show "no image"; do not retry.
} else if (response.ok) {
  const imageBlob = await response.blob(); // e.g. image/jpeg or image/png
}
```

### Authorization rules

| Caller | Result |
|---|---|
| Submitting Meter Reader | `200` for their own reading's image. |
| Supervisor | `200` for any reading's image, for review and audit. |
| Administrator | `200` for any reading's image, for support and audit. |
| Other Meter Reader | `403`; cross-reader image access is refused. |
| Cashier / Billing Clerk / other staff | `403`. |
| Anonymous | `401`. |

### Missing image and missing reading

- A reading that exists but has no attached image returns `404` with
  `{"detail": "Reading does not have an attached meter image."}`.
- A nonexistent reading returns `404` with `{"detail": "Not found."}`.
- A foreign reading requested by a Meter Reader returns `403` with
  `{"detail": "You do not have permission to view this meter reading image."}`
  and does not expose the image bytes. Only a nonexistent reading or a reading
  without an attached image returns `404`.

`has_image` and `image_url` in history/detail/worklist tell the client whether
fetching is worthwhile. When `has_image` is `false`, `image_url` is `null`; do
not construct an image URL from `reading_id` alone.

### Content handling and security headers

- Supported stored formats are JPEG and PNG.
- Successful responses stream the original image bytes.
- `Content-Type` is `image/jpeg` or `image/png`.
- `X-Content-Type-Options: nosniff` prevents content-type sniffing.
- `Content-Disposition: inline` indicates displayable evidence, not a download.
- Images attached to a reading are immutable under the V1 contract; a corrected
  observation is a follow-up workflow, not an image replacement endpoint.

### Image errors

| Status | Meaning | Example body |
|---|---|---|
| `401` | Missing, malformed, or expired access token. | See [Authentication failures](#authentication-failures). |
| `403` | Authenticated caller is not the submitting Meter Reader, a Supervisor, or an Administrator. | `{"detail": "You do not have permission to view this meter reading image."}` |
| `404` | Reading does not exist, or it has no attached image. | `{"detail": "Reading does not have an attached meter image."}` |

---

## Deferred Capabilities and Known Limitations

These capabilities are intentionally outside the `1.0.0` contract. They are
recorded here so the mobile project does not build against behavior the backend
has not promised.

- **No mobile batch synchronization endpoint.** No `/api/v1/plumber/.../batch/`
  or `/sync/` route exists or is planned for V1. Staff CSV import remains the
  only batch path, and it is a staff-managed admin workflow.
- **No mobile queue implementation in this repository.** Local SQLite queueing,
  durable image files, connectivity monitoring, retry scheduling, and
  synchronization screens belong to the separate mobile repository.
- **No reading correction, update, or delete API.** History is read-only.
  `PUT`, `PATCH`, and `DELETE` on a reading return `405`. A corrected
  observation is a follow-up workflow; it cannot replace the original image or
  reopen a rejected stop in V1.
- **No image replacement endpoint.** An attached image is immutable for the
  lifetime of the reading.
- **No pagination.** Worklist and reading-history responses are complete JSON
  arrays in V1.
- **No generated TypeScript client or SDK.** The mobile repository starts with a
  small typed wrapper and may adopt generation after the contract stabilizes.
- **No GraphQL.** REST/DRF remains the contract.
- **No Postman or Insomnia collection as the source of truth.** The committed
  `docs/openapi.yaml` and this guide are authoritative.
- **No maps, GPS, barcode scanning, push notifications, mobile payment
  collection, or mobile supervisor workflows.**
- **No complete OpenAPI for every staff/admin endpoint.** Staff payment routes
  appear in the generated document because they share `/api/v1/`, but they are
  not part of the mobile commitment.
- **Refresh-token rotation and blacklisting are disabled.** A refresh token
  remains valid for its full 7-day lifetime.

## Mobile Repository Handoff Checklist

- [ ] Target contract version `1.0.0` and API boundary `/api/v1/`.
- [ ] Read this guide together with the generated [`docs/openapi.yaml`](openapi.yaml)
      and the capability status in
      [`docs/PLUMBER_MOBILE_API_AUDIT.md`](PLUMBER_MOBILE_API_AUDIT.md).
- [ ] Implement JWT obtain/refresh against the documented lifetimes and failure
      responses, storing tokens only in platform secure storage.
- [ ] Implement the worklist from server-defined Route Stop order and trust the
      server's `is_writable`, progress totals, previous reading, consumption,
      abnormal flag, tariff preview, review status, billability, and rejection
      reasons.
- [ ] Generate one `client_submission_id` per queued observation, persist it with
      the payload and image, and reuse it unchanged on every retry.
- [ ] Classify retries exactly as the retry decision table specifies; never retry
      `400`, `403`, or `409` unchanged.
- [ ] Fetch meter images through the authenticated image endpoint, never through
      a raw media URL or an unauthenticated image component.
- [ ] Do not implement CSV upload, a mobile batch endpoint, or a second
      synchronization protocol. Staff CSV import remains separate.
- [ ] Keep the contract and mobile implementation coordinated through linked
      backend/mobile issues or pull requests as described in
      [API Version and Change Coordination](#api-version-and-change-coordination).
- [ ] Re-run the contract checks below before either repository releases.

## Verification and Quality Gate Commands

Run the following commands to execute and verify the quality and security gates:

```bash
# 1. Mobile API contract gate (also run by .github/workflows/contract.yml)
python manage.py spectacular --file docs/openapi.yaml --validate
git diff --exit-code -- docs/openapi.yaml
pytest apps/billing/tests/test_api_contract.py

# 2. Code Quality & Formatting
ruff check .
ruff format --check .

# 3. Django Model & Migration Checks
python manage.py makemigrations --check --dry-run
python manage.py check

# 4. Full Test Suite & Coverage
pytest --cov=apps --cov-report=term-missing

# 5. Security Scans
bandit -r apps config -x "*/tests/*"
pip-audit -r requirements.txt

# 6. Production Deployment Readiness Check
python manage.py check --deploy --settings=config.settings.production
```

The contract CI job fails if schema generation or validation fails, if
`docs/openapi.yaml` differs from the regenerated artifact, or if any contract
test fails. The contract tests also cover the human-guide operation coverage,
CSV-import compatibility, and the absence of a mobile batch synchronization
endpoint.
