# 08 — Offline & Synchronization Design

## Principle

GramCred is local-first.

The user can continue core work without internet.

## Local state

Each device has:
- local database;
- local encrypted/protected file store;
- durable sync queue;
- local event/audit history;
- local cache;
- local backup schedule.

## Change flow

```text
User action
  ↓
Validate
  ↓
Commit local transaction
  ↓
Append sync event
  ↓
Mark pending
  ↓
Return success to user
```

Cloud sync happens later.

## Online flow

```text
Pending events
  ↓
Batch
  ↓
Encrypt
  ↓
Upload
  ↓
Server validates/authenticates
  ↓
Server stores
  ↓
Acknowledgement
  ↓
Client marks synced
```

## Multi-device

Use UUID/ULID IDs generated locally.

A second device:
1. authenticates;
2. is approved;
3. obtains authorized workspace key material;
4. downloads encrypted data/change history;
5. verifies integrity;
6. materializes local state.

## Conflict resolution

Do not silently last-write-wins financial records.

For each entity classify conflict policy:
- mergeable;
- versioned;
- manual resolution;
- append-only.

Transactions should preferably be append-only/correction-based, reducing conflict risk.

## Retry

Use:
- exponential backoff;
- bounded retries;
- jitter;
- dead-letter/error state;
- manual retry.

## Sync storms

When many devices reconnect:
- limit concurrency;
- batch events;
- server-side queue;
- client-side jitter;
- backpressure;
- incremental sync;
- resumable uploads.

## Cache stampede prevention

For cloud services:
- TTL jitter;
- request coalescing/single-flight;
- stale-while-revalidate;
- distributed locks only where needed;
- background refresh;
- bounded concurrency.

Never let a single expiry timestamp cause all clients to refresh simultaneously.

## Network failures

Any operation can be interrupted halfway.

Sync must be idempotent using event IDs/idempotency keys.

## Clock skew

Do not rely solely on client wall-clock time for ordering.
Use server sequence/causal metadata where required.
Store client timestamp only as metadata.

## Offline authentication

A previously authorized device may unlock local access while offline according to a configurable security policy.

Sensitive actions can require recent online verification or local re-authentication.

## Sync status UI

Always show:
- Offline;
- Syncing;
- Synced;
- Pending;
- Conflict;
- Failed.

Never make the user guess whether their data is safe.
