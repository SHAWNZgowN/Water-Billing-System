# Keep the Mobile Client in a Separate Repository

The Expo/React Native mobile client will live in a separate repository from the Django backend. The projects have different languages, dependency managers, release processes, CI requirements, and deployment credentials; they will coordinate through the versioned `/api/v1/` contract rather than a shared source tree.

**Consequences**: Mobile releases remain independently deployable and the backend repository avoids JavaScript workspace configuration, while API changes require linked pull requests and explicit contract coordination.
