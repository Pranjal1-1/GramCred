"""SQLite repository adapters implementing domain persistence ports.

All SQL statements use parameterized queries. Timestamps are stored
in canonical UTC ISO-8601 format and IDs use ULIDs.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from gramcred.domain.ports import (
    AuditEvent,
    AuditLogger,
    BackupRecord,
    Repository,
    SettingsRepository,
)
from gramcred.domain.value_objects import new_id, utc_now_iso
from gramcred.infrastructure.database.engine import connection_read, transaction


class SqliteRepository(Repository):
    """Base SQLite repository with connectivity health checking."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def health_check(self) -> bool:
        """Return True if a trivial query succeeds on the connection."""
        try:
            with connection_read(self._conn):
                row = self._conn.execute("SELECT 1").fetchone()
            return row is not None and int(row[0]) == 1
        except sqlite3.Error:
            return False


class SqliteSettingsRepository(SqliteRepository, SettingsRepository):
    """SQLite adapter for application key-value system settings."""

    def get(self, key: str) -> str | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                "SELECT value FROM system_settings WHERE key = ?",
                (key,),
            ).fetchone()
        return str(row["value"]) if row is not None else None

    def set(self, key: str, value: str, description: str = "") -> None:
        now = utc_now_iso()
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO system_settings (key, value, description, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    description = CASE
                        WHEN excluded.description != '' THEN excluded.description
                        ELSE system_settings.description
                    END,
                    updated_at = excluded.updated_at
                """,
                (key, value, description, now),
            )

    def delete(self, key: str) -> bool:
        with transaction(self._conn):
            cursor = self._conn.execute(
                "DELETE FROM system_settings WHERE key = ?",
                (key,),
            )
            return cursor.rowcount > 0

    def list_all(self) -> dict[str, str]:
        with connection_read(self._conn):
            rows = self._conn.execute(
                "SELECT key, value FROM system_settings ORDER BY key ASC"
            ).fetchall()
        return {str(row["key"]): str(row["value"]) for row in rows}


class SqliteAuditLogger(SqliteRepository, AuditLogger):
    """Append-only SQLite adapter for security and integrity audit events."""

    def record(
        self,
        event_type: str,
        actor: str,
        summary: str,
        *,
        entity_type: str = "",
        entity_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> AuditEvent:
        event = AuditEvent(
            id=new_id(),
            event_type=event_type,
            actor=actor,
            entity_type=entity_type,
            entity_id=entity_id,
            summary=summary,
            metadata=dict(metadata) if metadata is not None else {},
            created_at=utc_now_iso(),
        )
        metadata_json = json.dumps(event.metadata, sort_keys=True, separators=(",", ":"))
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO audit_events (
                    id, event_type, actor, entity_type, entity_id,
                    summary, metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.event_type,
                    event.actor,
                    event.entity_type,
                    event.entity_id,
                    event.summary,
                    metadata_json,
                    event.created_at,
                ),
            )
        return event

    def list_events(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        event_type: str | None = None,
    ) -> list[AuditEvent]:
        bounded_limit = max(1, min(int(limit), 1000))
        bounded_offset = max(0, int(offset))

        with connection_read(self._conn):
            if event_type is not None:
                rows = self._conn.execute(
                    """
                    SELECT id, event_type, actor, entity_type, entity_id,
                           summary, metadata_json, created_at
                    FROM audit_events
                    WHERE event_type = ?
                    ORDER BY created_at DESC, id DESC
                    LIMIT ? OFFSET ?
                    """,
                    (event_type, bounded_limit, bounded_offset),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT id, event_type, actor, entity_type, entity_id,
                           summary, metadata_json, created_at
                    FROM audit_events
                    ORDER BY created_at DESC, id DESC
                    LIMIT ? OFFSET ?
                    """,
                    (bounded_limit, bounded_offset),
                ).fetchall()

        return [
            AuditEvent(
                id=str(row["id"]),
                event_type=str(row["event_type"]),
                actor=str(row["actor"]),
                entity_type=str(row["entity_type"]),
                entity_id=str(row["entity_id"]),
                summary=str(row["summary"]),
                metadata=json.loads(str(row["metadata_json"])),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]


class SqliteBackupMetadataRepository(SqliteRepository):
    """SQLite persistence for local backup catalog metadata."""

    def save(self, record: BackupRecord) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO backups (
                    id, file_path, sha256, size_bytes, schema_version,
                    encrypted, verified, note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    sha256 = excluded.sha256,
                    size_bytes = excluded.size_bytes,
                    encrypted = excluded.encrypted,
                    verified = excluded.verified,
                    note = excluded.note
                """,
                (
                    record.id,
                    record.file_path,
                    record.sha256,
                    record.size_bytes,
                    record.schema_version,
                    1 if record.encrypted else 0,
                    1 if record.verified else 0,
                    record.note,
                    record.created_at,
                ),
            )

    def get(self, backup_id: str) -> BackupRecord | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, file_path, sha256, size_bytes, schema_version,
                       encrypted, verified, note, created_at
                FROM backups
                WHERE id = ?
                """,
                (backup_id,),
            ).fetchone()
        return self._row_to_record(row) if row is not None else None

    def list_recent(self, limit: int = 50) -> list[BackupRecord]:
        bounded_limit = max(1, min(int(limit), 500))
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, file_path, sha256, size_bytes, schema_version,
                       encrypted, verified, note, created_at
                FROM backups
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (bounded_limit,),
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> BackupRecord:
        return BackupRecord(
            id=str(row["id"]),
            file_path=str(row["file_path"]),
            sha256=str(row["sha256"]),
            size_bytes=int(row["size_bytes"]),
            schema_version=int(row["schema_version"]),
            encrypted=bool(row["encrypted"]),
            verified=bool(row["verified"]),
            note=str(row["note"]),
            created_at=str(row["created_at"]),
        )
