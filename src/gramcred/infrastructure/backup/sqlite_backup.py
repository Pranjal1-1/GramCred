"""Online SQLite backup and verified restore service.

Uses SQLite's native ``Connection.backup()`` API so snapshots are crash-safe
even while WAL mode is active.

NOTE: Stage 3 backups are integrity-verified (SHA-256 + PRAGMA integrity_check)
but **not yet encrypted at rest** (``BackupRecord.encrypted == False``). Client-side
encryption using the OS-protected key hierarchy will be added and tested in the
security hardening phase per docs/04_DATA_AND_DATABASE_DESIGN.md.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING

import structlog

from gramcred.domain.ports import BackupRecord, BackupService, RestoreReport
from gramcred.domain.value_objects import new_id, utc_now_iso
from gramcred.infrastructure.database.engine import get_schema_version
from gramcred.infrastructure.database.migrations import (
    LATEST_SCHEMA_VERSION,
    verify_integrity,
)
from gramcred.infrastructure.database.repositories import (
    SqliteAuditLogger,
    SqliteBackupMetadataRepository,
)

if TYPE_CHECKING:
    from gramcred.domain.ports import AuditLogger

logger = structlog.get_logger("gramcred.backup")

_CHUNK_SIZE = 1024 * 1024  # 1 MiB


class BackupError(RuntimeError):
    """Base error for backup and restore operations."""


class BackupVerificationError(BackupError):
    """Raised when a backup fails checksum or integrity verification."""


def compute_sha256(file_path: Path) -> str:
    """Compute the lowercase hex SHA-256 digest of ``file_path``."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while chunk := handle.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


class SqliteBackupService(BackupService):
    """Creates, verifies, lists, and restores online SQLite backups."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        backup_dir: Path,
        *,
        metadata_repo: SqliteBackupMetadataRepository | None = None,
        audit_logger: AuditLogger | None = None,
        actor: str = "system",
    ) -> None:
        self._conn = conn
        self._backup_dir = backup_dir
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        self._metadata_repo = metadata_repo or SqliteBackupMetadataRepository(conn)
        self._audit_logger = audit_logger or SqliteAuditLogger(conn)
        self._actor = actor

    def create_backup(self, note: str = "") -> BackupRecord:
        """Create a consistent online backup snapshot and record its metadata."""
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        backup_id = new_id()
        created_at = utc_now_iso()
        compact_ts = created_at.replace("-", "").replace(":", "").split(".")[0] + "Z"
        filename = f"gramcred-{compact_ts}-{backup_id}.db"
        final_path = self._backup_dir / filename
        temp_path = self._backup_dir / f".{filename}.tmp"

        try:
            dest_conn = sqlite3.connect(str(temp_path))
            try:
                self._conn.backup(dest_conn)
                dest_conn.commit()
            finally:
                dest_conn.close()

            # Verify structural integrity of the new backup before publishing it.
            self._check_sqlite_file(temp_path)
            os.replace(temp_path, final_path)
        except Exception:
            if temp_path.exists():
                temp_path.unlink()
            raise

        sha256 = compute_sha256(final_path)
        size_bytes = final_path.stat().st_size
        schema_version = get_schema_version(self._conn)

        sidecar_path = final_path.with_suffix(".db.sha256")
        sidecar_path.write_text(f"{sha256}  {final_path.name}\n", encoding="utf-8")

        record = BackupRecord(
            id=backup_id,
            file_path=str(final_path),
            sha256=sha256,
            size_bytes=size_bytes,
            schema_version=schema_version,
            created_at=created_at,
            encrypted=False,
            verified=True,
            note=note,
        )
        self._metadata_repo.save(record)
        self._audit_logger.record(
            event_type="backup.created",
            actor=self._actor,
            entity_type="backup",
            entity_id=backup_id,
            summary=f"Created verified local backup {final_path.name}",
            metadata={
                "size_bytes": size_bytes,
                "schema_version": schema_version,
                "encrypted": False,
                "sha256": sha256,
            },
        )
        logger.info(
            "backup.created",
            backup_id=backup_id,
            path=str(final_path),
            size_bytes=size_bytes,
            schema_version=schema_version,
        )
        return record

    def verify_backup(self, backup_id: str) -> bool:
        """Verify checksum and SQLite integrity for a recorded backup."""
        record = self._metadata_repo.get(backup_id)
        if record is None:
            return False

        backup_path = Path(record.file_path)
        if not backup_path.is_file():
            return False

        actual_sha256 = compute_sha256(backup_path)
        checksum_ok = hmac.compare_digest(actual_sha256, record.sha256)
        if not checksum_ok:
            logger.warning("backup.checksum_mismatch", backup_id=backup_id)
            self._update_verified(record, False)
            return False

        try:
            self._check_sqlite_file(backup_path)
        except BackupVerificationError:
            logger.warning("backup.integrity_failed", backup_id=backup_id)
            self._update_verified(record, False)
            return False

        self._update_verified(record, True)
        return True

    def list_backups(self, limit: int = 50) -> list[BackupRecord]:
        """List recorded backups newest-first."""
        return self._metadata_repo.list_recent(limit=limit)

    def restore_backup(self, backup_id: str) -> RestoreReport:
        """Verify ``backup_id``, take a safety backup, and restore into the live DB."""
        record = self._metadata_repo.get(backup_id)
        if record is None:
            raise BackupVerificationError(f"Unknown backup ID: {backup_id}")

        backup_path = Path(record.file_path)
        if not backup_path.is_file():
            raise BackupVerificationError(f"Backup file not found: {backup_path}")

        actual_sha256 = compute_sha256(backup_path)
        if not hmac.compare_digest(actual_sha256, record.sha256):
            raise BackupVerificationError(f"Checksum mismatch for backup {backup_id}")

        restored_schema = self._check_sqlite_file(backup_path)

        # Create a safety snapshot before mutating the live database.
        safety_backup = self.create_backup(note=f"Pre-restore safety backup before {backup_id}")

        # Commit any pending changes so SQLite's online restore starts cleanly.
        if self._conn.in_transaction:
            self._conn.commit()

        source_conn = sqlite3.connect(f"file:{backup_path.as_posix()}?mode=ro", uri=True)
        try:
            source_conn.backup(self._conn)
            self._conn.commit()
        finally:
            source_conn.close()

        post_check = verify_integrity(self._conn)
        restored_at = utc_now_iso()
        message = (
            "Backup restored and verified successfully"
            if post_check.ok
            else f"Backup restored with integrity warnings: {post_check.integrity_messages}"
        )

        # Re-record both the restored snapshot and pre-restore safety backup metadata
        # in the restored database (neither existed at snapshot time).
        self._metadata_repo.save(record)
        self._metadata_repo.save(safety_backup)
        self._audit_logger.record(
            event_type="backup.restored",
            actor=self._actor,
            entity_type="backup",
            entity_id=backup_id,
            summary=f"Restored database from backup {backup_id}",
            metadata={
                "safety_backup_id": safety_backup.id,
                "schema_version": restored_schema,
                "integrity_ok": post_check.ok,
            },
        )
        logger.info(
            "backup.restored",
            backup_id=backup_id,
            safety_backup_id=safety_backup.id,
            integrity_ok=post_check.ok,
        )
        return RestoreReport(
            backup_id=backup_id,
            restored_at=restored_at,
            safety_backup_id=safety_backup.id,
            schema_version=restored_schema,
            checksum_verified=True,
            integrity_ok=post_check.ok,
            message=message,
        )

    def _update_verified(self, record: BackupRecord, verified: bool) -> None:
        self._metadata_repo.save(
            BackupRecord(
                id=record.id,
                file_path=record.file_path,
                sha256=record.sha256,
                size_bytes=record.size_bytes,
                schema_version=record.schema_version,
                created_at=record.created_at,
                encrypted=record.encrypted,
                verified=verified,
                note=record.note,
            )
        )

    @staticmethod
    def _check_sqlite_file(file_path: Path) -> int:
        """Open a SQLite file read-only and verify integrity and schema version."""
        try:
            check_conn = sqlite3.connect(f"file:{file_path.as_posix()}?mode=ro", uri=True)
        except sqlite3.Error as exc:
            raise BackupVerificationError(f"Unable to open backup {file_path}: {exc}") from exc

        try:
            report = verify_integrity(check_conn)
            if not report.ok:
                raise BackupVerificationError(
                    f"Backup failed integrity check: {report.integrity_messages} "
                    f"(fk_violations={report.foreign_key_violations})"
                )
            schema_version = get_schema_version(check_conn)
            if schema_version <= 0 or schema_version > LATEST_SCHEMA_VERSION:
                raise BackupVerificationError(
                    f"Unsupported backup schema version: {schema_version}"
                )
            return schema_version
        except sqlite3.Error as exc:
            raise BackupVerificationError(f"Backup validation error: {exc}") from exc
        finally:
            check_conn.close()
