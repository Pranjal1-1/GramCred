"""Offline-first encrypted sync outbox, retry backoff, and conflict resolution.

Implements FR-017, FR-018, ADR-001, and ADR-005:
- Sensitive payloads are encrypted client-side with AES-256-GCM before queueing.
- Event IDs are globally unique ULIDs for idempotent server push.
- Failed pushes apply bounded exponential backoff + jitter (no thundering herd).
- Conflicts are preserved verbatim in ``sync_conflicts`` until explicitly resolved.
"""

from __future__ import annotations

import hashlib
import json
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import structlog

from gramcred.domain.value_objects import new_id, utc_now_iso
from gramcred.infrastructure.database.engine import connection_read, transaction

if TYPE_CHECKING:
    import sqlite3

    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.domain.ports import AuditLogger
    from gramcred.infrastructure.security.encryption import AesGcmEncryptor

logger = structlog.get_logger("gramcred.sync")

_MAX_BACKOFF_SECONDS = 3600


@dataclass(frozen=True)
class SyncEventRecord:
    """Durable local outbox item carrying client-side encrypted payload."""

    id: str
    entity_type: str
    entity_id: str
    operation: str
    version: int
    device_id: str
    payload_enc: str
    payload_sha256: str
    sync_state: str  # "pending" | "synced" | "conflict" | "retry"
    attempts: int
    last_error: str
    next_retry_at: str | None
    created_at: str
    synced_at: str | None


@dataclass(frozen=True)
class SyncConflictRecord:
    """Preserved local vs. remote conflict awaiting explicit human resolution."""

    id: str
    event_id: str
    entity_type: str
    entity_id: str
    local_payload_enc: str
    remote_payload_enc: str
    status: str  # "open" | "resolved"
    resolution: str
    resolved_by: str
    created_at: str
    resolved_at: str | None


@dataclass(frozen=True)
class PushResult:
    """Result returned by a ``SyncTransport.push`` call."""

    accepted_ids: tuple[str, ...]
    conflicts: tuple[tuple[str, str], ...] = ()  # (event_id, remote_payload_enc)


class SyncTransport(ABC):
    """Cloud sync boundary port (see docs/15_API_AND_CLOUD_CONTRACT.md)."""

    @abstractmethod
    def push(self, events: list[SyncEventRecord]) -> PushResult:
        """Send encrypted outbox events idempotently to the cloud endpoint."""
        ...


def compute_backoff_seconds(attempts: int, *, base_seconds: int = 5) -> int:
    """Bounded exponential backoff with jitter to avoid thundering-herd retries."""
    exp = int(min(_MAX_BACKOFF_SECONDS, base_seconds * (2 ** max(0, attempts - 1))))
    jitter = random.randint(0, max(1, exp // 4))
    return int(min(_MAX_BACKOFF_SECONDS, exp + jitter))


class SyncService:
    """Coordinates encrypted local change queueing, push retries, and conflict resolution."""

    def __init__(
        self,
        *,
        conn: sqlite3.Connection,
        encryptor: AesGcmEncryptor,
        audit_logger: AuditLogger,
        transport: SyncTransport | None = None,
    ) -> None:
        self._conn = conn
        self._encryptor = encryptor
        self._audit_logger = audit_logger
        self._transport = transport

    def enqueue_event(
        self,
        *,
        entity_type: str,
        entity_id: str,
        operation: str,
        version: int,
        device_id: str,
        payload: dict[str, Any],
    ) -> SyncEventRecord:
        """Encrypt and queue a local mutation in the durable sync outbox."""
        event_id = new_id()
        plaintext = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        digest = hashlib.sha256(plaintext).hexdigest()
        # Bind ciphertext to event_id via AAD so envelopes cannot be swapped between events.
        payload_enc = self._encryptor.encrypt_bytes(plaintext, aad=event_id.encode("utf-8"))
        now = utc_now_iso()

        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO sync_events (
                    id, entity_type, entity_id, operation, version, device_id,
                    payload_enc, payload_sha256, sync_state, attempts,
                    last_error, next_retry_at, created_at, synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', 0, '', NULL, ?, NULL)
                """,
                (
                    event_id,
                    entity_type,
                    entity_id,
                    operation,
                    version,
                    device_id,
                    payload_enc,
                    digest,
                    now,
                ),
            )
        return SyncEventRecord(
            id=event_id,
            entity_type=entity_type,
            entity_id=entity_id,
            operation=operation,
            version=version,
            device_id=device_id,
            payload_enc=payload_enc,
            payload_sha256=digest,
            sync_state="pending",
            attempts=0,
            last_error="",
            next_retry_at=None,
            created_at=now,
            synced_at=None,
        )

    def decrypt_event_payload(self, event: SyncEventRecord) -> dict[str, Any]:
        """Decrypt and verify integrity of a queued event payload."""
        raw = self._encryptor.decrypt_bytes(event.payload_enc, aad=event.id.encode("utf-8"))
        if hashlib.sha256(raw).hexdigest() != event.payload_sha256:
            raise ValueError(f"Sync event payload checksum mismatch: {event.id}")
        data: dict[str, Any] = json.loads(raw.decode("utf-8"))
        return data

    def push_pending(self, *, limit: int = 50) -> dict[str, int]:
        """Attempt idempotent push of pending/retryable events via transport."""
        if self._transport is None:
            return {"synced": 0, "conflicts": 0, "failed": 0}

        pending = self._list_pending(limit=limit)
        if not pending:
            return {"synced": 0, "conflicts": 0, "failed": 0}

        now_dt = datetime.now(UTC)
        now_iso = now_dt.isoformat().replace("+00:00", "Z")
        try:
            result = self._transport.push(pending)
        except Exception as exc:
            for ev in pending:
                attempts = ev.attempts + 1
                delay = compute_backoff_seconds(attempts)
                next_retry = (
                    (now_dt + timedelta(seconds=delay)).isoformat().replace("+00:00", "Z")
                )
                with transaction(self._conn):
                    self._conn.execute(
                        """
                        UPDATE sync_events
                        SET sync_state = 'retry',
                            attempts = ?,
                            last_error = ?,
                            next_retry_at = ?
                        WHERE id = ?
                        """,
                        (attempts, str(exc)[:240], next_retry, ev.id),
                    )
            logger.warning("sync.push_failed", count=len(pending), error=str(exc))
            return {"synced": 0, "conflicts": 0, "failed": len(pending)}

        synced_count = 0
        for eid in result.accepted_ids:
            with transaction(self._conn):
                cur = self._conn.execute(
                    """
                    UPDATE sync_events
                    SET sync_state = 'synced', synced_at = ?, attempts = attempts + 1
                    WHERE id = ?
                    """,
                    (now_iso, eid),
                )
                synced_count += cur.rowcount

        conflict_count = 0
        by_id = {e.id: e for e in pending}
        for eid, remote_enc in result.conflicts:
            conflict_ev = by_id.get(eid)
            if conflict_ev is None:
                continue
            conflict_id = new_id()
            with transaction(self._conn):
                self._conn.execute(
                    "UPDATE sync_events SET sync_state = 'conflict', attempts = attempts + 1 WHERE id = ?",
                    (eid,),
                )
                self._conn.execute(
                    """
                    INSERT INTO sync_conflicts (
                        id, event_id, entity_type, entity_id,
                        local_payload_enc, remote_payload_enc,
                        status, resolution, resolved_by, created_at, resolved_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'open', '', '', ?, NULL)
                    """,
                    (
                        conflict_id,
                        eid,
                        conflict_ev.entity_type,
                        conflict_ev.entity_id,
                        conflict_ev.payload_enc,
                        remote_enc,
                        now_iso,
                    ),
                )
            conflict_count += 1
            self._audit_logger.record(
                event_type="sync.conflict_detected",
                actor="system:sync",
                entity_type=conflict_ev.entity_type,
                entity_id=conflict_ev.entity_id,
                summary=f"Sync conflict preserved for event {eid}",
                metadata={"conflict_id": conflict_id, "event_id": eid},
            )

        return {"synced": synced_count, "conflicts": conflict_count, "failed": 0}

    def list_open_conflicts(self) -> list[SyncConflictRecord]:
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, event_id, entity_type, entity_id,
                       local_payload_enc, remote_payload_enc,
                       status, resolution, resolved_by, created_at, resolved_at
                FROM sync_conflicts
                WHERE status = 'open'
                ORDER BY created_at DESC
                """
            ).fetchall()
        return [
            SyncConflictRecord(
                id=str(r["id"]),
                event_id=str(r["event_id"]),
                entity_type=str(r["entity_type"]),
                entity_id=str(r["entity_id"]),
                local_payload_enc=str(r["local_payload_enc"]),
                remote_payload_enc=str(r["remote_payload_enc"]),
                status=str(r["status"]),
                resolution=str(r["resolution"]),
                resolved_by=str(r["resolved_by"]),
                created_at=str(r["created_at"]),
                resolved_at=str(r["resolved_at"]) if r["resolved_at"] is not None else None,
            )
            for r in rows
        ]

    def resolve_conflict(
        self,
        actor: AuthenticatedContext,
        conflict_id: str,
        *,
        resolution: str,
    ) -> bool:
        """Explicitly mark a preserved sync conflict resolved by a human actor."""
        clean_res = resolution.strip()
        if clean_res not in {"keep_local", "accept_remote", "merged"}:
            raise ValueError(f"Invalid conflict resolution: {resolution!r}")
        now = utc_now_iso()
        with transaction(self._conn):
            cur = self._conn.execute(
                """
                UPDATE sync_conflicts
                SET status = 'resolved', resolution = ?, resolved_by = ?, resolved_at = ?
                WHERE id = ? AND status = 'open'
                """,
                (clean_res, f"user:{actor.user_id}", now, conflict_id),
            )
        if cur.rowcount > 0:
            self._audit_logger.record(
                event_type="sync.conflict_resolved",
                actor=f"user:{actor.user_id}",
                entity_type="sync_conflict",
                entity_id=conflict_id,
                summary=f"Resolved sync conflict {conflict_id} ({clean_res})",
            )
            return True
        return False

    def _list_pending(self, *, limit: int) -> list[SyncEventRecord]:
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, entity_type, entity_id, operation, version, device_id,
                       payload_enc, payload_sha256, sync_state, attempts,
                       last_error, next_retry_at, created_at, synced_at
                FROM sync_events
                WHERE sync_state IN ('pending', 'retry')
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (max(1, min(int(limit), 500)),),
            ).fetchall()
        return [
            SyncEventRecord(
                id=str(r["id"]),
                entity_type=str(r["entity_type"]),
                entity_id=str(r["entity_id"]),
                operation=str(r["operation"]),
                version=int(r["version"]),
                device_id=str(r["device_id"]),
                payload_enc=str(r["payload_enc"]),
                payload_sha256=str(r["payload_sha256"]),
                sync_state=str(r["sync_state"]),
                attempts=int(r["attempts"]),
                last_error=str(r["last_error"]),
                next_retry_at=str(r["next_retry_at"]) if r["next_retry_at"] is not None else None,
                created_at=str(r["created_at"]),
                synced_at=str(r["synced_at"]) if r["synced_at"] is not None else None,
            )
            for r in rows
        ]
