# 19 — System Failure Playbook

## Database unavailable/corrupt

1. Stop writes to affected store.
2. Preserve logs.
3. Attempt safe recovery.
4. Restore last verified backup if required.
5. Verify integrity.
6. Replay safe pending events where possible.
7. Inform user clearly.

## Power loss during write

Use transactional commits and durable sync queue.
On restart:
- run integrity checks;
- recover incomplete work;
- never mark uncommitted records as committed.

## Cloud unavailable

Continue offline.
Queue sync.
Retry with exponential backoff + jitter.
Do not block financial entry.

## Sync interrupted

Events remain pending until acknowledged.
Duplicate delivery must be idempotent.

## Conflict

Show conflict center.
Never silently discard financial changes.

## Disk full

Warn early.
Stop non-critical background tasks.
Protect active data.
Provide cleanup/backup guidance.

## External API unavailable

Use last known data with freshness timestamp.
Mark forecast inputs stale if applicable.

## ML model failure

Do not crash the whole application.
Use last valid result or approved deterministic fallback.
Clearly mark fallback status.

## Backup failure

Keep previous verified backup.
Retry.
Show alert.
Do not replace the last good backup with a bad backup.

## Corrupted backup

Reject restore.
Preserve original.
Attempt next verified backup.

## Lost device

Revoke device remotely.
Revoke sessions.
Require new device authorization.
Local encryption protects offline data.

## Security incident

Preserve evidence.
Revoke affected credentials/tokens.
Rotate keys where required.
Disable compromised integrations.
Record incident.
Follow incident-response procedure.
