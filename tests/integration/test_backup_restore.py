"""Integration tests for online SQLite backup and verified restore."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from gramcred.infrastructure.backup import BackupVerificationError, SqliteBackupService
from gramcred.infrastructure.database.engine import (
    close_engine,
    create_engine,
    initialize_schema,
)
from gramcred.infrastructure.database.repositories import (
    SqliteAuditLogger,
    SqliteSettingsRepository,
)

if TYPE_CHECKING:
    import sqlite3


@pytest.mark.integration
class TestSqliteBackupService:
    """Tests for backup creation, verification, tamper detection, and restore."""

    def test_create_and_verify_online_backup(
        self,
        db_connection: sqlite3.Connection,
        tmp_data_dir: Path,
    ) -> None:
        initialize_schema(db_connection)
        settings = SqliteSettingsRepository(db_connection)
        settings.set("workspace.name", "Kisan Co-op")

        service = SqliteBackupService(db_connection, tmp_data_dir / "backups")
        record = service.create_backup(note="Initial snapshot")

        assert Path(record.file_path).is_file()
        assert Path(record.file_path).with_suffix(".db.sha256").is_file()
        assert record.verified is True
        assert record.encrypted is False  # Explicitly honest in Stage 3
        assert service.verify_backup(record.id) is True

        backups = service.list_backups()
        assert len(backups) == 1
        assert backups[0].id == record.id

        # Audit event should be recorded.
        audit = SqliteAuditLogger(db_connection)
        events = audit.list_events(event_type="backup.created")
        assert len(events) == 1
        assert events[0].entity_id == record.id

    def test_tampered_backup_is_detected_and_rejected(
        self,
        db_connection: sqlite3.Connection,
        tmp_data_dir: Path,
    ) -> None:
        initialize_schema(db_connection)
        service = SqliteBackupService(db_connection, tmp_data_dir / "backups")
        record = service.create_backup(note="Will tamper")

        # Tamper with backup file contents.
        backup_path = Path(record.file_path)
        data = bytearray(backup_path.read_bytes())
        data[0] ^= 0xFF
        backup_path.write_bytes(bytes(data))

        assert service.verify_backup(record.id) is False
        with pytest.raises(BackupVerificationError, match="Checksum mismatch"):
            service.restore_backup(record.id)

    def test_restore_recovers_data_and_creates_safety_backup(
        self,
        tmp_db_path: Path,
        tmp_data_dir: Path,
    ) -> None:
        conn = create_engine(tmp_db_path, wal_mode=True)
        try:
            initialize_schema(conn)
            settings = SqliteSettingsRepository(conn)
            settings.set("status", "good")

            service = SqliteBackupService(conn, tmp_data_dir / "backups")
            snapshot = service.create_backup(note="Before change")

            # Mutate live DB after backup.
            settings.set("status", "bad")
            assert settings.get("status") == "bad"

            report = service.restore_backup(snapshot.id)
            assert report.checksum_verified is True
            assert report.integrity_ok is True
            assert report.safety_backup_id is not None

            listed_ids = {b.id for b in service.list_backups()}
            assert report.safety_backup_id in listed_ids
            assert snapshot.id in listed_ids

            # Restored data should reflect the snapshot state.
            assert settings.get("status") == "good"

            # Restore event logged in the restored DB.
            audit = SqliteAuditLogger(conn)
            restored_events = audit.list_events(event_type="backup.restored")
            assert len(restored_events) == 1
            assert restored_events[0].metadata["safety_backup_id"] == report.safety_backup_id
        finally:
            close_engine(conn)
