# 15 — API & Cloud Contract

## Principle

The API is a synchronization/control boundary, not the source of business truth.

## Future service areas

- Auth
- Device management
- Workspace
- Sync
- Backup
- Metadata
- Jobs
- Notifications

## API requirements

- HTTPS only;
- versioned endpoints;
- authentication;
- authorization;
- rate limiting;
- idempotency keys;
- request IDs;
- pagination;
- bounded payload sizes;
- structured errors.

## Sync endpoint concept

```text
POST /v1/sync/push
GET  /v1/sync/pull
POST /v1/sync/ack
POST /v1/sync/conflicts/{id}/resolve
```

These are conceptual contracts; final schema must be specified before implementation.

## Idempotency

Every client change event has a globally unique event ID.
Server must safely accept duplicate delivery without duplicating the mutation.

## Error model

Machine-readable:
- code;
- message;
- retryable;
- correlation_id;
- details.

Never return secrets or internal stack traces.

## Pagination

Cursor-based pagination for large collections.

## Jobs

Long operations return a job identifier where appropriate.

## Rate limits

Apply endpoint/user/device/IP limits.
Return retry guidance for throttled requests.

## Third-party external data APIs (Stage 7+ reference)

When implementing optional external data connectors (e.g., weather, commodity, or currency feeds), consult `https://github.com/public-apis/public-apis` to evaluate candidate public APIs (see ADR-012 in `docs/21_DECISIONS.md`).

All external API integrations must:
- sit behind domain port interfaces as replaceable infrastructure adapters;
- degrade gracefully when offline (ADR-001);
- enforce timeouts, bounded retries with exponential backoff + jitter, and caching.
