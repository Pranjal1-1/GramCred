"""Integration tests for schema migrations and SQLite repositories."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

import pytest

from gramcred.domain.value_objects import is_valid_ulid
from gramcred.infrastructure.database.engine import (
    SCHEMA_VERSION,
    check_integrity,
    close_engine,
    create_engine,
    get_schema_version,
    initialize_schema,
    transaction,
)
from gramcred.infrastructure.database.migrations import (
    LATEST_SCHEMA_VERSION,
    Migration,
    apply_migrations,
    get_applied_migrations,
)
from gramcred.infrastructure.database.repositories import (
    SqliteAuditLogger,
    SqliteSettingsRepository,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.integration
class TestMigrations:
    """Tests for atomic migration execution and upgrade paths."""

    def test_upgrades_existing_v1_database_to_latest(self, tmp_db_path: Path) -> None:
        """A Milestone 1 (v1) database should upgrade cleanly to v2."""
        conn = create_engine(tmp_db_path)
        try:
            apply_migrations(conn, target_version=1)
            assert get_schema_version(conn) == 1

            initialize_schema(conn)
            assert get_schema_version(conn) == SCHEMA_VERSION == LATEST_SCHEMA_VERSION
            applied = get_applied_migrations(conn)
            assert [row[0] for row in applied] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
            assert check_integrity(conn).ok
        finally:
            close_engine(conn)

    def test_failed_migration_rolls_back_atomically(self, db_connection: sqlite3.Connection) -> None:
        """A migration raising an error must roll back DDL and version record."""
        initialize_schema(db_connection)
        broken = Migration(
            version=LATEST_SCHEMA_VERSION + 1,
            description="Broken migration",
            up_statements=(
                "CREATE TABLE should_rollback (id TEXT PRIMARY KEY)",
                "SELECT * FROM nonexistent_table",
            ),
        )
        with pytest.raises(sqlite3.OperationalError):
            apply_migrations(
                db_connection,
                target_version=LATEST_SCHEMA_VERSION + 1,
                migrations=(broken,),
            )

        assert get_schema_version(db_connection) == LATEST_SCHEMA_VERSION
        row = db_connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='should_rollback'"
        ).fetchone()
        assert row is None

    def test_transaction_rolls_back_on_exception(self, db_connection: sqlite3.Connection) -> None:
        """transaction() helper should roll back uncommitted writes on failure."""
        initialize_schema(db_connection)
        with pytest.raises(RuntimeError, match="boom"), transaction(db_connection):
            db_connection.execute(
                "INSERT INTO system_settings (key, value, description, updated_at) "
                "VALUES (?, ?, ?, ?)",
                ("temp", "1", "", "2026-01-01T00:00:00Z"),
            )
            raise RuntimeError("boom")

        repo = SqliteSettingsRepository(db_connection)
        assert repo.get("temp") is None


@pytest.mark.integration
class TestSettingsRepository:
    """Tests for SqliteSettingsRepository CRUD operations."""

    def test_settings_crud_and_listing(self, db_connection: sqlite3.Connection) -> None:
        initialize_schema(db_connection)
        repo = SqliteSettingsRepository(db_connection)

        assert repo.health_check() is True
        assert repo.get("missing") is None

        repo.set("currency", "INR", description="Default display currency")
        repo.set("locale", "en-IN")
        assert repo.get("currency") == "INR"

        # Updating value without passing description preserves existing description.
        repo.set("currency", "USD")
        assert repo.get("currency") == "USD"
        row = db_connection.execute(
            "SELECT description FROM system_settings WHERE key = ?", ("currency",)
        ).fetchone()
        assert row["description"] == "Default display currency"

        assert repo.list_all() == {"currency": "USD", "locale": "en-IN"}
        assert repo.delete("locale") is True
        assert repo.delete("locale") is False


@pytest.mark.integration
class TestAuditLogger:
    """Tests for append-only SqliteAuditLogger."""

    def test_records_and_paginates_events(self, db_connection: sqlite3.Connection) -> None:
        initialize_schema(db_connection)
        audit = SqliteAuditLogger(db_connection)

        e1 = audit.record("auth.login", "user:1", "Signed in", metadata={"device": "win11"})
        e2 = audit.record("setting.updated", "user:1", "Updated currency", entity_type="setting", entity_id="currency")
        assert is_valid_ulid(e1.id)
        assert is_valid_ulid(e2.id)

        all_events = audit.list_events(limit=10)
        assert [e.id for e in all_events] == [e2.id, e1.id]

        filtered = audit.list_events(event_type="auth.login")
        assert len(filtered) == 1
        assert filtered[0].metadata == {"device": "win11"}

    def test_audit_events_are_append_only(self, db_connection: sqlite3.Connection) -> None:
        """Database triggers must block UPDATE and DELETE on audit_events."""
        initialize_schema(db_connection)
        audit = SqliteAuditLogger(db_connection)
        event = audit.record("backup.created", "system", "Snapshot created")

        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db_connection.execute(
                "UPDATE audit_events SET summary = 'tampered' WHERE id = ?",
                (event.id,),
            )

        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db_connection.execute(
                "DELETE FROM audit_events WHERE id = ?",
                (event.id,),
            )
