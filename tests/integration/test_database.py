"""Integration tests for the local SQLite database engine."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

import pytest

from gramcred.infrastructure.database.engine import (
    SCHEMA_VERSION,
    close_engine,
    create_engine,
    get_schema_version,
    initialize_schema,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.integration
class TestDatabaseEngine:
    """Tests for SQLite engine creation, pragmas, and schema tracking."""

    def test_create_engine_enables_wal_and_foreign_keys(self, tmp_path: Path) -> None:
        """Database engine should create parent dirs and enable safety pragmas."""
        db_path = tmp_path / "nested" / "gramcred.db"
        conn = create_engine(db_path, wal_mode=True, busy_timeout_ms=3000)
        try:
            assert db_path.is_file()
            journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
            busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]

            assert journal_mode.lower() == "wal"
            assert foreign_keys == 1
            assert busy_timeout == 3000
        finally:
            close_engine(conn)

    def test_schema_version_before_and_after_init(self, db_connection: sqlite3.Connection) -> None:
        """Schema version starts at 0 and reaches SCHEMA_VERSION after init."""
        assert get_schema_version(db_connection) == 0

        initialize_schema(db_connection)
        assert get_schema_version(db_connection) == SCHEMA_VERSION

        # Calling initialize_schema again must be idempotent.
        initialize_schema(db_connection)
        assert get_schema_version(db_connection) == SCHEMA_VERSION

        count = db_connection.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0]
        assert count == SCHEMA_VERSION

    def test_schema_persists_across_reopen(self, tmp_db_path: Path) -> None:
        """Schema version must survive closing and reopening the database."""
        conn1 = create_engine(tmp_db_path)
        initialize_schema(conn1)
        close_engine(conn1)

        conn2 = create_engine(tmp_db_path)
        try:
            assert get_schema_version(conn2) == SCHEMA_VERSION
        finally:
            close_engine(conn2)

    def test_close_engine_prevents_further_queries(self, tmp_db_path: Path) -> None:
        """Closed connection should raise ProgrammingError on further use."""
        conn = create_engine(tmp_db_path)
        close_engine(conn)
        with pytest.raises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")
