"""Encrypted local SQLite database vault and crash-safe legacy migration.

Stores the local SQLite database at rest as a ``GCENC001`` AES-256-GCM encrypted
container (``gramcred.db.enc``). Uses SQLite's ``serialize()`` / ``deserialize()``
API with private ``:memory:`` connections so no plaintext database or WAL file is
written to disk during normal operation.

See ``docs/25_DATA_AT_REST_ENCRYPTION.md`` for threat model and limitations.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog

from gramcred.domain.value_objects import new_id, utc_now_iso
from gramcred.infrastructure.database.engine import (
    batch_commit_hooks,
    check_integrity,
    get_connection_lock,
    get_schema_version,
    initialize_schema,
    register_commit_hook,
    unregister_commit_hook,
)
from gramcred.infrastructure.security.aead_container import (
    decrypt_container_bytes,
    encrypt_container_bytes,
    write_container_file_atomic,
)
from gramcred.infrastructure.security.encryption import EncryptionError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from gramcred.infrastructure.security.key_manager import KeyManager

logger = structlog.get_logger("gramcred.database.encrypted_vault")

_MIGRATION_STATE_FILENAME = "migration_state.json"


class DatabaseMigrationError(RuntimeError):
    """Raised when legacy plaintext -> encrypted DB migration cannot safely proceed."""


class VaultPersistenceError(RuntimeError):
    """Raised when the encrypted database container cannot be durably persisted."""


@dataclass(frozen=True)
class MigrationReport:
    """Verification report produced by ``migrate_plaintext_database``."""

    source_plaintext_path: str
    encrypted_db_path: str
    safety_backup_path: str
    legacy_backup_path: str
    schema_version: int
    key_id: str
    table_row_counts: dict[str, int]
    verified: bool


def _collect_table_row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Count rows in every non-internal SQLite table for lossless migration proof."""
    rows = conn.execute(
        """
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
        ORDER BY name ASC
        """
    ).fetchall()
    counts: dict[str, int] = {}
    for row in rows:
        name = str(row[0])
        safe_name = name.replace('"', '""')
        count_row = conn.execute(f'SELECT COUNT(*) FROM "{safe_name}"').fetchone()
        counts[name] = int(count_row[0]) if count_row is not None else 0
    return counts


def _write_migration_state(state_path: Path, phase: str, **details: object) -> None:
    payload = json.dumps(
        {"phase": phase, "updated_at": utc_now_iso(), **details},
        indent=2,
        sort_keys=True,
    )
    fd, tmp_name = tempfile.mkstemp(dir=str(state_path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, state_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _normalize_bytes_for_memory(db_bytes: bytes) -> bytes:
    """Switch SQLite WAL header flags (bytes 18-19) to rollback mode for ``:memory:``.

    Only call on already-checkpointed serialized bytes; SQLite refuses to run
    ``PRAGMA integrity_check`` on an in-memory WAL DB because no ``-wal`` file exists.
    """
    if len(db_bytes) >= 20 and (db_bytes[18] == 2 or db_bytes[19] == 2):
        buf = bytearray(db_bytes)
        buf[18] = 1
        buf[19] = 1
        return bytes(buf)
    return db_bytes


def _open_memory_from_bytes(db_bytes: bytes) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.deserialize(_normalize_bytes_for_memory(db_bytes))
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


class EncryptedDatabaseVault:
    """Manages an authenticated AES-256-GCM encrypted SQLite container.

    When ``auto_checkpoint=True`` (the default), every committed top-level SQLite
    transaction via ``engine.transaction()`` synchronously serializes, encrypts,
    round-trip verifies, fsyncs, and atomically replaces the container file so
    committed records survive abrupt process termination.
    """

    def __init__(
        self,
        db_enc_path: Path,
        key_manager: KeyManager,
        *,
        auto_checkpoint: bool = True,
        on_save_status: Callable[[bool, str], None] | None = None,
    ) -> None:
        self._db_enc_path = db_enc_path
        self._key_manager = key_manager
        self._auto_checkpoint = auto_checkpoint
        self._on_save_status = on_save_status
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self._loaded_key_id: str | None = None
        self._dirty = False
        self._save_count = 0
        self._last_saved_at: str | None = None
        self._last_save_error: str | None = None

    @property
    def db_enc_path(self) -> Path:
        return self._db_enc_path

    @property
    def loaded_key_id(self) -> str | None:
        return self._loaded_key_id

    @property
    def is_dirty(self) -> bool:
        """True when in-memory committed mutations have not yet been durably saved."""
        with self._lock:
            return self._dirty

    @property
    def save_count(self) -> int:
        with self._lock:
            return self._save_count

    @property
    def last_saved_at(self) -> str | None:
        with self._lock:
            return self._last_saved_at

    @property
    def last_save_error(self) -> str | None:
        with self._lock:
            return self._last_save_error

    def set_status_callback(self, callback: Callable[[bool, str], None] | None) -> None:
        """Attach or clear a callback notified after checkpoint attempts."""
        with self._lock:
            self._on_save_status = callback

    def _cleanup_stale_temp_files(self) -> None:
        """Remove orphaned ``*.tmp`` artifacts beside ``gramcred.db.enc`` safely."""
        parent = self._db_enc_path.parent
        if not parent.is_dir():
            return
        prefix = self._db_enc_path.name
        for candidate in parent.iterdir():
            if candidate.is_file() and candidate.name.startswith(prefix) and candidate.suffix == ".tmp":
                with suppress(OSError):
                    candidate.unlink()
                    logger.warning("encrypted_vault.stale_temp_removed", filename=candidate.name)

    def _notify_status(self, ok: bool, message: str) -> None:
        cb = self._on_save_status
        if cb is not None:
            with suppress(Exception):
                cb(ok, message)

    def _on_transaction_committed(self) -> None:
        """Post-commit hook: mark dirty and immediately checkpoint when enabled."""
        with self._lock:
            self._dirty = True
            should_save = self._auto_checkpoint and self._conn is not None
        if should_save:
            self.save()

    @contextmanager
    def batch_checkpoint(self) -> Iterator[None]:
        """Coalesce multiple committed transactions into a single encrypted save."""
        if self._conn is None:
            yield
            return
        with batch_commit_hooks(self._conn):
            yield

    def open(self) -> sqlite3.Connection:
        """Decrypt the container into a private ``:memory:`` SQLite connection."""
        with self._lock:
            if self._conn is not None:
                return self._conn

            self._cleanup_stale_temp_files()

            if self._db_enc_path.is_file():
                container = self._db_enc_path.read_bytes()
                key_id, db_bytes = decrypt_container_bytes(
                    container,
                    key_manager=self._key_manager,
                    expected_purpose="db",
                )
                conn = _open_memory_from_bytes(db_bytes)
                integrity = check_integrity(conn)
                if not integrity.ok:
                    conn.close()
                    raise EncryptionError(
                        f"Decrypted database failed integrity check: {integrity.integrity_messages}"
                    )
                self._loaded_key_id = key_id
                self._conn = conn
                self._lock = get_connection_lock(conn)
                self._dirty = False
                self._last_save_error = None
                register_commit_hook(conn, self._on_transaction_committed)
                logger.info("encrypted_vault.opened", key_id=key_id)
                return conn

            # Fresh encrypted database initialization (defer commit hook until post-migration save).
            conn = sqlite3.connect(":memory:", check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            initialize_schema(conn)
            self._conn = conn
            self._lock = get_connection_lock(conn)
            self._dirty = True
            self.save()
            register_commit_hook(conn, self._on_transaction_committed)
            logger.info("encrypted_vault.initialized", key_id=self._loaded_key_id)
            return conn

    def save(self, *, key_id: str | None = None) -> str:
        """Serialize, encrypt, verify, and atomically persist the active DB container."""
        with self._lock:
            if self._conn is None:
                raise RuntimeError("Encrypted database vault is not open")

            try:
                if self._conn.in_transaction:
                    self._conn.commit()

                db_bytes = self._conn.serialize()
                target_kid = key_id or self._key_manager.active_key_id
                container = encrypt_container_bytes(
                    db_bytes,
                    key_manager=self._key_manager,
                    purpose="db",
                    key_id=target_kid,
                )
                # Verify container round-trip before replacing live encrypted file.
                verified_kid, _ = decrypt_container_bytes(
                    container,
                    key_manager=self._key_manager,
                    expected_purpose="db",
                )
                write_container_file_atomic(self._db_enc_path, container)
            except Exception as exc:
                self._dirty = True
                sanitized = f"{type(exc).__name__}: {exc}"
                self._last_save_error = sanitized
                logger.error("encrypted_vault.save_failed", error_type=type(exc).__name__)
                self._notify_status(False, "Vault save failed - check disk space or permissions")
                raise VaultPersistenceError(
                    f"Failed to persist encrypted database safely ({type(exc).__name__}): {exc}"
                ) from exc

            self._loaded_key_id = verified_kid
            self._dirty = False
            self._save_count += 1
            self._last_saved_at = utc_now_iso()
            self._last_save_error = None
            self._notify_status(True, "Database ready")
            return verified_kid

    def flush(self) -> bool:
        """Persist encrypted state only when uncommitted-to-disk changes exist."""
        with self._lock:
            if self._conn is None:
                return False
            if not self._dirty and self._db_enc_path.is_file():
                return False
            self.save()
            return True

    def reencrypt_to_active_key(self) -> str:
        """Re-encrypt the live container under the keyring's active Root Key."""
        return self.save(key_id=self._key_manager.active_key_id)

    def close(self, *, save: bool = True) -> None:
        """Optionally persist encrypted state and close the in-memory connection."""
        with self._lock:
            if self._conn is None:
                return
            conn = self._conn
            unregister_commit_hook(conn, self._on_transaction_committed)
            save_error: VaultPersistenceError | None = None
            try:
                if save and (self._dirty or not self._db_enc_path.is_file()):
                    self.save()
            except VaultPersistenceError as exc:
                save_error = exc
            finally:
                conn.close()
                self._conn = None
            if save_error is not None:
                raise save_error


def migrate_plaintext_database(
    plaintext_db_path: Path,
    encrypted_db_path: Path,
    backup_dir: Path,
    key_manager: KeyManager,
    *,
    fail_after_phase: str | None = None,
) -> MigrationReport:
    """Safely migrate a legacy plaintext SQLite DB to ``GCENC001`` with zero data loss.

    ``fail_after_phase`` exists strictly for fault-injection testing of interrupted
    migrations and recovery paths.
    """
    if not plaintext_db_path.is_file():
        raise DatabaseMigrationError(f"Plaintext database not found: {plaintext_db_path}")
    if encrypted_db_path.is_file():
        raise DatabaseMigrationError(
            f"Refusing to overwrite existing encrypted database: {encrypted_db_path}"
        )

    backup_dir.mkdir(parents=True, exist_ok=True)
    state_path = encrypted_db_path.parent / _MIGRATION_STATE_FILENAME
    tmp_enc_path = encrypted_db_path.with_suffix(encrypted_db_path.suffix + ".tmp")

    # 1. Inspect and checkpoint legacy plaintext database.
    source_conn = sqlite3.connect(str(plaintext_db_path))
    source_conn.row_factory = sqlite3.Row
    try:
        with suppress(sqlite3.OperationalError):
            source_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        integrity = check_integrity(source_conn)
        if not integrity.ok:
            raise DatabaseMigrationError(
                f"Legacy database failed integrity check: {integrity.integrity_messages}"
            )
        source_schema = get_schema_version(source_conn)
        source_counts = _collect_table_row_counts(source_conn)
        plaintext_bytes = source_conn.serialize()
    finally:
        source_conn.close()

    _write_migration_state(
        state_path,
        "started",
        source=str(plaintext_db_path),
        target=str(encrypted_db_path),
    )
    if fail_after_phase == "started":
        raise RuntimeError("Simulated interruption after migration start")

    # 2. Write and verify an encrypted pre-migration safety backup.
    safety_id = new_id()
    safety_backup_path = backup_dir / f"gramcred-pre-migration-{safety_id}.gcbackup"
    safety_container = encrypt_container_bytes(
        plaintext_bytes,
        key_manager=key_manager,
        purpose="backup",
    )
    write_container_file_atomic(safety_backup_path, safety_container)
    # Round-trip verify safety backup immediately.
    _, check_safety_bytes = decrypt_container_bytes(
        safety_backup_path.read_bytes(),
        key_manager=key_manager,
        expected_purpose="backup",
    )
    safety_check_conn = _open_memory_from_bytes(check_safety_bytes)
    try:
        if not check_integrity(safety_check_conn).ok:
            raise DatabaseMigrationError("Encrypted safety backup failed integrity verification")
    finally:
        safety_check_conn.close()

    _write_migration_state(
        state_path,
        "safety_backup_verified",
        safety_backup=str(safety_backup_path),
    )
    if fail_after_phase == "safety_backup_verified":
        raise RuntimeError("Simulated interruption after safety backup")

    # 3. Encrypt to temporary container file and verify exact per-table row counts.
    db_container = encrypt_container_bytes(
        plaintext_bytes,
        key_manager=key_manager,
        purpose="db",
    )
    write_container_file_atomic(tmp_enc_path, db_container)

    key_id, decrypted_bytes = decrypt_container_bytes(
        tmp_enc_path.read_bytes(),
        key_manager=key_manager,
        expected_purpose="db",
    )
    verify_conn = _open_memory_from_bytes(decrypted_bytes)
    try:
        verify_integrity_res = check_integrity(verify_conn)
        if not verify_integrity_res.ok:
            raise DatabaseMigrationError("Encrypted DB container failed integrity verification")
        verify_schema = get_schema_version(verify_conn)
        verify_counts = _collect_table_row_counts(verify_conn)
        if verify_schema != source_schema or verify_counts != source_counts:
            raise DatabaseMigrationError(
                "Encrypted DB verification mismatch against source database"
            )
    finally:
        verify_conn.close()

    _write_migration_state(
        state_path,
        "container_verified",
        tmp_container=str(tmp_enc_path),
        key_id=key_id,
    )
    if fail_after_phase == "container_verified":
        raise RuntimeError("Simulated interruption before final atomic rename")

    # 4. Atomic swap to final encrypted path and retire legacy plaintext DB to .legacy.bak.
    os.replace(tmp_enc_path, encrypted_db_path)
    legacy_backup_path = plaintext_db_path.with_suffix(plaintext_db_path.suffix + ".legacy.bak")
    if legacy_backup_path.exists():
        legacy_backup_path = plaintext_db_path.with_suffix(
            f"{plaintext_db_path.suffix}.{safety_id}.legacy.bak"
        )
    os.replace(plaintext_db_path, legacy_backup_path)
    for suffix in ("-wal", "-shm"):
        side = plaintext_db_path.with_name(plaintext_db_path.name + suffix)
        if side.exists():
            os.replace(side, legacy_backup_path.with_name(legacy_backup_path.name + suffix))

    _write_migration_state(
        state_path,
        "completed",
        encrypted_db=str(encrypted_db_path),
        legacy_backup=str(legacy_backup_path),
        safety_backup=str(safety_backup_path),
        key_id=key_id,
    )
    logger.info(
        "database.encrypted_migration_completed",
        schema_version=source_schema,
        table_count=len(source_counts),
        key_id=key_id,
    )
    return MigrationReport(
        source_plaintext_path=str(plaintext_db_path),
        encrypted_db_path=str(encrypted_db_path),
        safety_backup_path=str(safety_backup_path),
        legacy_backup_path=str(legacy_backup_path),
        schema_version=source_schema,
        key_id=key_id,
        table_row_counts=source_counts,
        verified=True,
    )


def recover_interrupted_migration(
    plaintext_db_path: Path,
    encrypted_db_path: Path,
    key_manager: KeyManager,
) -> str:
    """Recover cleanly from an interrupted plaintext -> encrypted migration.

    Returns a short recovery status string describing the action taken.
    """
    tmp_enc_path = encrypted_db_path.with_suffix(encrypted_db_path.suffix + ".tmp")
    state_path = encrypted_db_path.parent / _MIGRATION_STATE_FILENAME

    if tmp_enc_path.exists():
        tmp_enc_path.unlink()

    if encrypted_db_path.is_file() and plaintext_db_path.is_file():
        try:
            _, dec = decrypt_container_bytes(
                encrypted_db_path.read_bytes(),
                key_manager=key_manager,
                expected_purpose="db",
            )
            conn = _open_memory_from_bytes(dec)
            try:
                ok = check_integrity(conn).ok
            finally:
                conn.close()
        except Exception:
            ok = False

        if ok:
            legacy_bak = plaintext_db_path.with_suffix(plaintext_db_path.suffix + ".legacy.bak")
            os.replace(plaintext_db_path, legacy_bak)
            _write_migration_state(state_path, "completed_via_recovery")
            return "retired_plaintext_after_verifying_encrypted"

        encrypted_db_path.unlink()
        _write_migration_state(state_path, "rolled_back_corrupt_encrypted")
        return "removed_corrupt_encrypted_kept_plaintext"

    if not encrypted_db_path.is_file() and plaintext_db_path.is_file():
        _write_migration_state(state_path, "aborted_kept_plaintext")
        return "cleaned_temp_kept_plaintext"

    return "no_recovery_needed"
