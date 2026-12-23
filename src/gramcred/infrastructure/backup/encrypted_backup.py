"""Encrypted online SQLite backup and verified restore service (Stage 13A).

Snapshots via SQLite's ``Connection.backup()`` into a private ``:memory:`` DB
and encrypts immediately into a ``GCENC001`` AES-256-GCM ``.gcbackup`` file.
Zero plaintext backup files ever touch disk.
"""

from __future__ import annotations

import hmac
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING

import structlog

from gramcred.domain.ports import BackupRecord, BackupService, RestoreReport
from gramcred.domain.value_objects import new_id, utc_now_iso
from gramcred.infrastructure.backup.sqlite_backup import (
    BackupVerificationError,
    compute_sha256,
)
from gramcred.infrastructure.database.encrypted_vault import _normalize_bytes_for_memory
from gramcred.infrastructure.database.engine import get_schema_version
from gramcred.infrastructure.database.migrations import (
    LATEST_SCHEMA_VERSION,
    verify_integrity,
)
from gramcred.infrastructure.database.repositories import (
    SqliteAuditLogger,
    SqliteBackupMetadataRepository,
)
from gramcred.infrastructure.security.aead_container import (
    decrypt_container_bytes,
    encrypt_container_bytes,
    write_container_file_atomic,
)
from gramcred.infrastructure.security.encryption import EncryptionError

if TYPE_CHECKING:
    from gramcred.domain.ports import AuditLogger
    from gramcred.infrastructure.security.key_manager import KeyManager

logger = structlog.get_logger("gramcred.backup.encrypted")


class EncryptedBackupService(BackupService):
    """Creates, verifies, rotates, lists, and restores AES-256-GCM backups."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        backup_dir: Path,
        key_manager: KeyManager,
        *,
        metadata_repo: SqliteBackupMetadataRepository | None = None,
        audit_logger: AuditLogger | None = None,
        actor: str = "system",
    ) -> None:
        self._conn = conn
        self._backup_dir = backup_dir
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        self._key_manager = key_manager
        self._metadata_repo = metadata_repo or SqliteBackupMetadataRepository(conn)
        self._audit_logger = audit_logger or SqliteAuditLogger(conn)
        self._actor = actor

    def create_backup(self, note: str = "") -> BackupRecord:
        """Create an encrypted, verified ``.gcbackup`` snapshot without touching plaintext disk."""
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        backup_id = new_id()
        created_at = utc_now_iso()
        compact_ts = created_at.replace("-", "").replace(":", "").split(".")[0] + "Z"
        filename = f"gramcred-{compact_ts}-{backup_id}.gcbackup"
        final_path = self._backup_dir / filename

        # Snapshot into an in-memory SQLite DB so plaintext never touches disk.
        mem_conn = sqlite3.connect(":memory:")
        try:
            self._conn.backup(mem_conn)
            mem_conn.commit()
            schema_version = self._verify_memory_conn(mem_conn)
            plaintext_bytes = _normalize_bytes_for_memory(mem_conn.serialize())
        finally:
            mem_conn.close()

        container = encrypt_container_bytes(
            plaintext_bytes,
            key_manager=self._key_manager,
            purpose="backup",
        )
        write_container_file_atomic(final_path, container)

        # Verify ciphertext round-trip before recording success.
        self._decrypt_and_verify_file(final_path)

        sha256 = compute_sha256(final_path)
        size_bytes = final_path.stat().st_size
        sidecar = final_path.with_suffix(".gcbackup.sha256")
        sidecar.write_text(f"{sha256}  {final_path.name}\n", encoding="utf-8")

        record = BackupRecord(
            id=backup_id,
            file_path=str(final_path),
            sha256=sha256,
            size_bytes=size_bytes,
            schema_version=schema_version,
            created_at=created_at,
            encrypted=True,
            verified=True,
            note=note,
        )
        self._metadata_repo.save(record)
        self._audit_logger.record(
            event_type="backup.created",
            actor=self._actor,
            entity_type="backup",
            entity_id=backup_id,
            summary=f"Created encrypted verified backup {final_path.name}",
            metadata={
                "size_bytes": size_bytes,
                "schema_version": schema_version,
                "encrypted": True,
                "sha256": sha256,
            },
        )
        logger.info("backup.encrypted_created", backup_id=backup_id, size_bytes=size_bytes)
        return record

    def verify_backup(self, backup_id: str) -> bool:
        """Verify ciphertext SHA-256, AEAD tag, and decrypted SQLite integrity."""
        record = self._metadata_repo.get(backup_id)
        if record is None:
            return False
        backup_path = Path(record.file_path)
        if not backup_path.is_file():
            return False

        actual_sha256 = compute_sha256(backup_path)
        if not hmac.compare_digest(actual_sha256, record.sha256):
            self._update_verified(record, False)
            return False

        try:
            self._decrypt_and_verify_file(backup_path)
        except (BackupVerificationError, EncryptionError):
            self._update_verified(record, False)
            return False

        self._update_verified(record, True)
        return True

    def list_backups(self, limit: int = 50) -> list[BackupRecord]:
        return self._metadata_repo.list_recent(limit=limit)

    def restore_backup(self, backup_id: str) -> RestoreReport:
        """Verify, take an encrypted pre-restore safety snapshot, and restore in memory."""
        record = self._metadata_repo.get(backup_id)
        if record is None:
            raise BackupVerificationError(f"Unknown backup ID: {backup_id}")
        backup_path = Path(record.file_path)
        if not backup_path.is_file():
            raise BackupVerificationError(f"Backup file not found: {backup_path}")

        actual_sha256 = compute_sha256(backup_path)
        if not hmac.compare_digest(actual_sha256, record.sha256):
            raise BackupVerificationError(f"Checksum mismatch for backup {backup_id}")

        restored_schema, plaintext_bytes = self._decrypt_and_verify_file(backup_path)
        safety_backup = self.create_backup(note=f"Pre-restore safety backup before {backup_id}")

        if self._conn.in_transaction:
            self._conn.commit()

        src_conn = sqlite3.connect(":memory:")
        try:
            src_conn.deserialize(_normalize_bytes_for_memory(plaintext_bytes))
            src_conn.backup(self._conn)
            self._conn.commit()
        finally:
            src_conn.close()

        post_check = verify_integrity(self._conn)
        self._metadata_repo.save(record)
        self._metadata_repo.save(safety_backup)
        self._audit_logger.record(
            event_type="backup.restored",
            actor=self._actor,
            entity_type="backup",
            entity_id=backup_id,
            summary=f"Restored encrypted backup {backup_id}",
            metadata={
                "safety_backup_id": safety_backup.id,
                "schema_version": restored_schema,
                "integrity_ok": post_check.ok,
                "encrypted": True,
            },
        )
        return RestoreReport(
            backup_id=backup_id,
            restored_at=utc_now_iso(),
            safety_backup_id=safety_backup.id,
            schema_version=restored_schema,
            checksum_verified=True,
            integrity_ok=post_check.ok,
            message=(
                "Encrypted backup restored and verified successfully"
                if post_check.ok
                else f"Encrypted backup restored with warnings: {post_check.integrity_messages}"
            ),
        )

    def reencrypt_backup(self, backup_id: str) -> BackupRecord:
        """Re-encrypt an existing backup under the keyring's newly rotated active key."""
        record = self._metadata_repo.get(backup_id)
        if record is None:
            raise BackupVerificationError(f"Unknown backup ID: {backup_id}")
        backup_path = Path(record.file_path)
        schema_version, plaintext_bytes = self._decrypt_and_verify_file(backup_path)

        new_container = encrypt_container_bytes(
            plaintext_bytes,
            key_manager=self._key_manager,
            purpose="backup",
        )
        write_container_file_atomic(backup_path, new_container)
        new_sha256 = compute_sha256(backup_path)
        sidecar = backup_path.with_suffix(".gcbackup.sha256")
        sidecar.write_text(f"{new_sha256}  {backup_path.name}\n", encoding="utf-8")

        updated = BackupRecord(
            id=record.id,
            file_path=str(backup_path),
            sha256=new_sha256,
            size_bytes=backup_path.stat().st_size,
            schema_version=schema_version,
            created_at=record.created_at,
            encrypted=True,
            verified=True,
            note=record.note,
        )
        self._metadata_repo.save(updated)
        return updated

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

    def _decrypt_and_verify_file(self, backup_path: Path) -> tuple[int, bytes]:
        try:
            _, plaintext_bytes = decrypt_container_bytes(
                backup_path.read_bytes(),
                key_manager=self._key_manager,
                expected_purpose="backup",
            )
        except EncryptionError as exc:
            raise BackupVerificationError(f"Backup decryption/auth failed: {exc}") from exc

        mem_conn = sqlite3.connect(":memory:")
        mem_conn.row_factory = sqlite3.Row
        try:
            mem_conn.deserialize(_normalize_bytes_for_memory(plaintext_bytes))
            schema_version = self._verify_memory_conn(mem_conn)
            return schema_version, plaintext_bytes
        except sqlite3.Error as exc:
            raise BackupVerificationError(f"Decrypted backup SQLite error: {exc}") from exc
        finally:
            mem_conn.close()

    @staticmethod
    def _verify_memory_conn(conn: sqlite3.Connection) -> int:
        report = verify_integrity(conn)
        if not report.ok:
            raise BackupVerificationError(
                f"Backup failed integrity check: {report.integrity_messages} "
                f"(fk_violations={report.foreign_key_violations})"
            )
        schema_version = get_schema_version(conn)
        if schema_version <= 0 or schema_version > LATEST_SCHEMA_VERSION:
            raise BackupVerificationError(
                f"Unsupported backup schema version: {schema_version}"
            )
        return schema_version
