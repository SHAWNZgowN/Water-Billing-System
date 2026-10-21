# Make Mobile API Documentation a Release Gate

Before implementing the mobile UI, the backend will publish and verify the mobile-required API contract. The contract will combine an OpenAPI schema generated from Django REST Framework with `drf-spectacular`, development Swagger UI, and a human-readable guide covering workflow rules that a schema cannot express, including authentication, permissions, idempotency, retry behavior, conflicts, review status, and protected images.

**Consequences**: Documentation work becomes the first project phase and exposes backend gaps before mobile implementation. The mobile UI may begin only after the core contract is generated, documented, tested, and either implemented or explicitly deferred.
