# Plumber Mobile API Documentation Plan

## Purpose

Create a stable, testable contract between the Django backend and the future Expo/React Native mobile repository before mobile UI implementation begins.

## Agreed toolchain

### Backend repository

- Django REST Framework remains the API implementation.
- `drf-spectacular` generates the OpenAPI schema from the DRF views and serializers.
- Swagger UI provides interactive development documentation.
- `docs/PLUMBER_API_CONTRACT.md` is the current draft human-readable contract and will be reconciled with the implementation.
- An exported `docs/openapi.yaml` becomes the machine-readable contract artifact.
- Pytest/DRF tests verify observable contract behavior.
- Existing Ruff, migration, security, and deployment checks remain part of the quality gate.
- GitHub Actions verifies tests and schema generation on pull requests.

### Future mobile repository

- Expo/React Native with TypeScript.
- Expo Router for navigation.
- TanStack Query for server state.
- Secure token storage, SQLite queue metadata, durable image files, camera/image compression, connectivity detection, and UUID generation.
- Jest/React Native Testing Library for component and boundary tests.
- Maestro or an equivalent device runner for critical Android flows.
- A small typed API wrapper initially; generated TypeScript client code is deferred.

Postman or Insomnia may be used for ad-hoc debugging, but neither is the source of truth. Redoc, generated clients, and batch synchronization APIs are also deferred.

## Documentation-first sequence

### 1. Reconcile the domain and existing decisions

- Preserve CSV import as a staff-managed/fallback workflow.
- Document mobile individual idempotent submissions as a separate workflow.
- Use the canonical terms in `docs/CONTEXT.md`: Meter Reader, Route, Route Stop, Route Assignment, Meter Condition, and Reading Review Status.
- Keep the accepted decisions in `docs/adr/0002` through `docs/adr/0004`.

### 2. Audit the current API against the mobile requirement

Compare the implementation, routes, serializers, tests, and current contract against the mobile-required surface:

- JWT token obtain and refresh
- Assigned worklist and Route Assignment detail
- Ordered Route Stops
- Individual reading submission
- Reading history and detail
- Permission-checked meter image retrieval

Classify every item as implemented, implemented but undocumented, incomplete, or deferred. Do not let the mobile guide promise an endpoint that the backend does not provide.

### 3. Generate the machine-readable contract

- Add and configure `drf-spectacular`.
- Add schema annotations where automatic discovery is insufficient.
- Generate `docs/openapi.yaml`.
- Expose Swagger UI only through an intentional development/documentation route.
- Include authentication, request bodies, response bodies, enums, error responses, multipart images, and status codes.

### 4. Complete the human-readable guide

Expand the current contract with the behavior that OpenAPI alone cannot capture:

- Access-token and refresh-token lifetimes
- Role and object-level permissions
- Reading validation and billing-period rules
- `client_submission_id` generation and stable replay behavior
- Retryable versus non-retryable failures
- `409 Conflict` handling
- Image retention, upload, and protected retrieval rules
- Review status, rejection reasons, and server-authoritative calculations
- API versioning and change coordination with the mobile repository

### 5. Add the contract quality gate

The documentation phase is complete when:

- The OpenAPI schema generates successfully.
- Swagger UI loads in development.
- The human guide and schema agree with the implementation.
- Contract tests cover auth, permissions, worklists, submissions, history, conflicts, throttling, and images.
- Every known gap is implemented or explicitly recorded as deferred.
- The schema and guide are committed to the backend repository.

### 6. Begin mobile UI implementation

Only after the documentation gate passes, create the separate mobile repository and implement authentication, worklists, reading capture, offline queueing, retry, history, and image viewing against the verified contract.
