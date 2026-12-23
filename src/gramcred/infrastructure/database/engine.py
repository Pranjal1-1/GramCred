"""GramCred local SQLite database engine.

Provides crash-safe SQLite access with WAL mode, busy timeout,
atomic transaction helper, integrity verification, and versioned
migrations. Follows ADR-010 and ADR-013.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import TYPE_CHECKING

import structlog

from gramcred.infrastructure.database.migrations import (
    LATEST_SCHEMA_VERSION,
    IntegrityReport,
    apply_migrations,
    verify_integrity,
)
from gramcred.infrastructure.database.migrations import (
    get_schema_version as _get_schema_version,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

logger = structlog.get_logger("gramcred.database")

# Current schema version — driven by migrations.py
SCHEMA_VERSION = LATEST_SCHEMA_VERSION


def create_engine(
    db_path: Path,
    wal_mode: bool = True,
    busy_timeout_ms: int = 5000,
) -> sqlite3.Connection:
    """Create and configure a SQLite connection.

    Enables:
    - WAL mode for crash safety and concurrent reads
    - Foreign keys enforcement
    - Busy timeout for contention handling
    - UTF-8 encoding
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(
        str(db_path),
        check_same_thread=False,
        detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES,
    )

    # Safety and performance pragmas
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)}")

    if wal_mode:
        conn.execute("PRAGMA journal_mode = WAL")

    conn.row_factory = sqlite3.Row

    logger.info("database.engine_created", db_path=str(db_path), wal_mode=wal_mode)
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a block inside an explicit SQLite transaction with rollback on error."""
    started_here = not conn.in_transaction
    if started_here:
        conn.execute("BEGIN")
    try:
        yield conn
    except Exception:
        if started_here and conn.in_transaction:
            conn.rollback()
        raise
    else:
        if started_here and conn.in_transaction:
            conn.commit()


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Get the current schema version from the database (0 if uninitialized)."""
    return _get_schema_version(conn)


def initialize_schema(conn: sqlite3.Connection) -> None:
    """Initialize or migrate the database schema to ``SCHEMA_VERSION``."""
    previous = get_schema_version(conn)
    resulting = apply_migrations(conn, target_version=SCHEMA_VERSION)
    if previous == 0 and resulting >= 1:
        logger.info("database.schema_initialized", version=resulting)


def check_integrity(conn: sqlite3.Connection) -> IntegrityReport:
    """Verify structural integrity and foreign-key constraints."""
    return verify_integrity(conn)


def close_engine(conn: sqlite3.Connection) -> None:
    """Safely close the database connection."""
    try:
        conn.close()
        logger.info("database.engine_closed")
    except Exception:
        logger.exception("database.close_error")
