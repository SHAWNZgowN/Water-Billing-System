# Support Mobile Individual Sync Alongside CSV Import

The system will retain CSV import as a staff-managed and fallback offline workflow while adding individual idempotent API submissions for the mobile Meter Reader client. These are separate ingestion paths: the mobile client owns its durable local queue and retries the same `client_submission_id`, while CSV import retains its batch preview, row-level validation, and audit trail. No batch synchronization endpoint is introduced for mobile.

**Consequences**: Existing office operations remain available, but the project must document and test two distinct reading-ingestion workflows without treating a CSV batch as a mobile synchronization session.
