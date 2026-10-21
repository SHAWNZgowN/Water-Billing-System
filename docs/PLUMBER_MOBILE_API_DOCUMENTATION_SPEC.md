# Plumber Mobile API Documentation Specification

## Problem Statement

The future Meter Reader mobile client will live in a separate repository from the Django backend, so the two projects need a clear and verifiable contract. The backend already contains important authentication, Route Assignment, Meter Reading submission, idempotency, history, and protected-image behavior, but the contract is split between implementation, tests, an incomplete human-readable document, and issue requirements.

The current documentation also needs to distinguish two offline workflows: staff-managed CSV import and the mobile client's individual queued API submissions. Without a single contract, mobile development could target undocumented endpoints, misunderstand retry and conflict behavior, or duplicate business rules that belong to the backend.

## Solution

Publish and verify the mobile-required API contract before implementing the mobile UI. Generate a machine-readable OpenAPI contract from Django REST Framework using `drf-spectacular`, expose Swagger UI for development, and maintain a human-readable Plumber API guide for workflow rules that a schema cannot fully express.

Audit the implementation against the agreed mobile surface, classify every endpoint as implemented, undocumented, incomplete, or deferred, and resolve or explicitly record each gap. The documentation phase is a release gate for the mobile project. The existing CSV import workflow remains available as a separate staff-managed or fallback workflow; it is not replaced by mobile synchronization.

## User Stories

1. As a Meter Reader, I want to understand how to obtain an access token, so that I can sign in from the mobile client.
2. As a Meter Reader, I want to refresh an access token using the documented refresh credential, so that an active session does not unexpectedly expire.
3. As a mobile developer, I want token lifetimes and authentication failure responses documented, so that the client can distinguish refresh, re-login, and ordinary data errors.
4. As a Meter Reader, I want to retrieve only my active Route Assignments, so that the mobile worklist does not expose another reader's field work.
5. As a mobile developer, I want Route Assignment identity, route name, route code, Billing Period, status, and progress totals documented, so that the worklist can show meaningful field progress.
6. As a Meter Reader, I want Route Stops returned in server-defined sequence order, so that I can follow the intended visit order.
7. As a Meter Reader, I want each Route Stop to include the Water Account, customer identity, location, account status, Meter identity, and meter status, so that I can identify the correct property and device.
8. As a Meter Reader, I want the previous applicable Meter Reading and current-period review state shown before submission, so that I can avoid wrong-meter readings and duplicate work.
9. As a mobile developer, I want the rules for writable and non-writable Route Stops documented, so that the client can disable invalid submissions before making a request.
10. As a Meter Reader, I want to submit a non-negative numeric Meter Reading with the documented precision and date rules, so that avoidable validation failures are prevented.
11. As a Meter Reader, I want to provide a structured Meter Condition, so that field observations such as damaged, leaking, inaccessible, or suspected tampering are recorded consistently.
12. As a Meter Reader, I want to add optional remarks, so that I can preserve useful field context without changing billing rules.
13. As a Meter Reader, I want to attach an optional meter image, so that supervisors can inspect field evidence.
14. As a mobile developer, I want multipart image constraints and upload failures documented, so that images can be resized, compressed, and submitted safely.
15. As a mobile developer, I want the backend to remain authoritative for previous readings, consumption, abnormal status, tariff preview, review status, billability, and rejection reasons, so that the mobile client does not duplicate billing logic.
16. As a Meter Reader, I want to generate one stable client submission identity before queuing a reading, so that retries remain tied to the original observation.
17. As a Meter Reader, I want to retry the exact same payload after a network timeout, so that the server can recognize the original submission.
18. As a mobile developer, I want successful first submissions and identical replays clearly distinguished, so that the client can mark both outcomes as synchronized without creating duplicates.
19. As a mobile developer, I want conflicting reuse of a client submission identity documented as a durable conflict, so that the client never silently changes or overwrites a queued observation.
20. As a mobile developer, I want retryable network, throttling, and temporary server failures distinguished from non-retryable validation and authorization failures, so that the queue can make safe retry decisions.
21. As a Meter Reader, I want to know which permissions apply to each endpoint, so that the client can explain access failures and avoid attempting supervisor-only actions.
22. As a supervisor, I want submitted readings to enter the existing pending, held, approved, or rejected review workflow, so that mobile submission does not bypass operational controls.
23. As a Meter Reader, I want to retrieve my own submitted reading history, so that I can confirm which observations reached the backend.
24. As a Meter Reader, I want to filter reading history by Billing Period and review state, so that I can find a specific submission.
25. As a Meter Reader, I want reading detail to include the submitted values, Meter Condition, remarks, review status, rejection reason, billability, and client submission identity, so that the server outcome is understandable.
26. As a Meter Reader, I want submitted images referenced through a permission-checked endpoint, so that image access remains protected.
27. As a supervisor or administrator, I want to inspect permitted reading history and images, so that support and audit work remain possible without weakening Meter Reader isolation.
28. As a Meter Reader, I want another reader's assignments, readings, and images to remain inaccessible, so that account and field data are not exposed through guessed identifiers.
29. As a backend developer, I want the OpenAPI schema generated from the API implementation, so that documentation stays close to the actual serializers, views, and permissions.
30. As a mobile developer, I want request and response examples for every mobile-required endpoint, so that integration can begin without guessing field names or formats.
31. As a backend developer, I want a documented API version and change-coordination rule, so that independent backend and mobile releases do not silently break one another.
32. As a project maintainer, I want the schema and human guide committed with the backend, so that the contract survives beyond an individual developer's local environment.
33. As a project maintainer, I want contract tests and schema generation checked in continuous integration, so that accidental API drift is detected before merging.
34. As a future mobile maintainer, I want known limitations and deferred endpoints recorded, so that the client does not depend on behavior that the backend has not promised.

## Implementation Decisions

- Use the existing Django REST Framework request/response boundary as the primary implementation and testing seam.
- Generate an OpenAPI schema with `drf-spectacular`. Add explicit schema annotations where automatic discovery cannot accurately describe serializers, permissions, multipart images, status codes, or error responses.
- Provide Swagger UI for interactive development documentation. It is a developer aid, not the source of truth.
- Maintain a human-readable Plumber API guide alongside the generated schema. The guide owns workflow semantics that OpenAPI cannot fully capture, including idempotent replay, conflict handling, retry classification, server-authoritative calculations, protected images, and the distinction between Meter Condition and Reading Review Status.
- Cover the mobile-required API surface: JWT token obtain and refresh, assigned worklist, Route Assignment detail, ordered Route Stops, individual Meter Reading submission, reading history and detail, and permission-checked image retrieval.
- Audit current routes, serializers, permissions, tests, and existing contract text before changing the API. Each mobile-required capability must be classified as implemented, implemented but undocumented, incomplete, or explicitly deferred.
- Make the smallest backend changes needed to align the verified contract with the agreed mobile workflow. Do not introduce speculative endpoints or duplicate business rules in the client.
- Keep `/api/v1/` as the API boundary and preserve the existing server-authoritative billing, review, throttling, image-security, and idempotency rules.
- Document JWT authentication, token lifetimes, role permissions, object-level isolation, validation rules, status codes, throttling, and retry behavior with representative examples.
- Document `client_submission_id` as a stable client-generated UUID scoped to the submitting user. An initial accepted request creates one reading; an identical replay returns the original result; a conflicting payload returns a durable conflict and does not overwrite the original.
- Document image upload constraints and require clients to use the permission-checked image endpoint with authentication rather than treating image references as public media URLs.
- Keep the mobile repository separate from the backend repository. Coordinate changes through the versioned API contract and linked pull requests or issues.
- Do not generate a TypeScript client during this documentation phase. The future mobile project will begin with a small typed API wrapper and can adopt generation after the contract stabilizes.
- Retain staff-managed CSV import as a separate offline or fallback workflow. Do not add a mobile batch synchronization endpoint.
- Commit the generated schema, human guide, glossary, and ADRs to the backend repository. The development documentation route may be protected or omitted from production exposure according to deployment policy.

## Testing Decisions

- Test observable HTTP behavior at the highest existing seam: authenticated DRF requests and responses plus successful OpenAPI generation. Avoid testing private serializer implementation, view internals, or documentation formatting details in isolation.
- Reuse the repository's existing DRF API test patterns for authentication, role permissions, reading submission, idempotency, history, image access, and route/worklist behavior.
- Verify token obtain, refresh, expiry handling, missing credentials, malformed credentials, and role-specific authorization.
- Verify worklist isolation, assignment filtering, Route Stop ordering, progress totals, account/meter identity, current-period review state, and non-writable stop behavior.
- Verify reading submission validation, numeric precision, Billing Period and date rules, Meter Condition, remarks, optional images, server-calculated fields, and review-state responses.
- Verify first submission, identical replay, conflicting `client_submission_id`, duplicate account/Billing Period protection, concurrent retry safety, and stable response identity.
- Verify retry classification for validation, authentication, authorization, throttling, network-equivalent failures, and temporary server failures.
- Verify reading history and detail isolation, filters, rejection reasons, billability, client submission identity, missing images, and administrator or supervisor visibility.
- Verify permission-checked image retrieval for the submitting Meter Reader, permitted supervisors/administrators, other Meter Readers, unauthorized roles, anonymous callers, and readings without images.
- Verify the generated OpenAPI document contains the mobile-required operations, request bodies, response schemas, authentication requirements, multipart details, status codes, and error shapes.
- Add a CI check that fails when schema generation or schema validation fails. Documentation examples should be checked against contract tests where practical.
- Preserve regression coverage for CSV import-created readings, which may not have Route Stops or client submission identities and must remain valid under the separate staff workflow.

## Out of Scope

- Expo/React Native UI implementation.
- Creation or configuration of the separate mobile repository.
- Mobile local SQLite queue implementation, durable image storage, connectivity monitoring, retry scheduling, or synchronization screens.
- Generated TypeScript clients or SDKs.
- A complete OpenAPI description of every staff/admin backend endpoint.
- Postman or Insomnia collections as the canonical contract.
- GraphQL, Apollo, or a GraphQL-to-REST migration.
- Batch mobile synchronization endpoints.
- Operating-system background synchronization.
- Maps, GPS, barcode scanning, push notifications, payment collection, or mobile supervisor workflows.
- Automatic billing, local tariff calculation, or mobile changes to review and billability rules.
- Removing or replacing the existing staff-managed CSV import workflow.

## Further Notes

- The current human-readable contract already captures substantial submission, idempotency, throttling, and protected-image behavior, but it must be reconciled with the implemented Route Assignment, worklist, and reading-history surface.
- The mobile UI is intentionally blocked until the documentation quality gate passes. This is a sequencing decision, not a commitment to document unrelated backend features first.
- The contract should describe the backend as the authority for previous readings, consumption, tariff previews, abnormal status, review status, billability, and rejection reasons.
- The separate repository decision reduces cross-language workspace configuration but makes explicit API change coordination essential.
- CSV import and mobile individual submission are both valid ingestion paths with different actors, persistence boundaries, and retry semantics; they should not be described as the same synchronization mechanism.
