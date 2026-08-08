"""GramCred local SQLite database engine.

Provides crash-safe SQLite access with WAL mode, busy timeout,
and a simple migration framework. Follows ADR-010.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import structlog

logger = structlog.get_logger("gramcred.database")

# Current schema version — increment when adding migrations
SCHEMA_VERSION = 1


def create_engine(db_path: Path, wal_mode: bool = True, busy_timeout_ms: int = 5000) -> sqlite3.Connection:
    """Create and configure a SQLite connection.

    Enables:
    - WAL mode for crash safety and concurrent reads
    - Foreign keys enforcement
    - Busy timeout for contention handling
    - UTF-8 encoding

    Args:
        db_path: Path to the SQLite database file.
        wal_mode: Enable WAL journal mode (recommended).
        busy_timeout_ms: Timeout in ms when database is locked.

    Returns:
        Configured sqlite3.Connection.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(
        str(db_path),
        check_same_thread=False,
        detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES,
    )

    # Safety and performance pragmas
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {busy_timeout_ms}")

    if wal_mode:
        conn.execute("PRAGMA journal_mode = WAL")

    # Use parameterized queries — never format SQL with f-strings
    conn.row_factory = sqlite3.Row

    logger.info("database.engine_created", db_path=str(db_path), wal_mode=wal_mode)

    return conn


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Get the current schema version from the database.

    Returns 0 if the schema_version table doesn't exist.
    """
    try:
        cursor = conn.execute(
            "SELECT version FROM schema_version ORDER BY version DESC LIMIT 1"
        )
        row = cursor.fetchone()
        return int(row["version"]) if row else 0
    except sqlite3.OperationalError:
        return 0


def initialize_schema(conn: sqlite3.Connection) -> None:
    """Initialize or migrate the database schema.

    Creates the schema_version tracking table and applies
    any pending migrations in order.
    """
    current = get_schema_version(conn)

    if current == 0:
        # First-time initialization
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS schema_version (
                version     INTEGER PRIMARY KEY,
                applied_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
                description TEXT NOT NULL
            );
        """)
        conn.execute(
            "INSERT OR IGNORE INTO schema_version (version, description) VALUES (?, ?)",
            (1, "Initial schema — schema version tracking"),
        )
        conn.commit()
        logger.info("database.schema_initialized", version=1)
        current = 1

    if current < SCHEMA_VERSION:
        _apply_migrations(conn, current)


def _apply_migrations(conn: sqlite3.Connection, from_version: int) -> None:
    """Apply schema migrations sequentially.

    Each migration is a function that takes a connection and
    advances the schema by one version.
    """
    migrations: dict[int, tuple[str, str]] = {
        # version: (description, SQL)
        # Future migrations go here:
        # 2: ("Add enterprises table", "CREATE TABLE ..."),
    }

    for version in sorted(migrations.keys()):
        if version > from_version:
            description, sql = migrations[version]
            logger.info("database.migrating", from_version=from_version, to_version=version)
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_version (version, description) VALUES (?, ?)",
                (version, description),
            )
            conn.commit()
            logger.info("database.migration_applied", version=version, description=description)


def close_engine(conn: sqlite3.Connection) -> None:
    """Safely close the database connection."""
    try:
        conn.close()
        logger.info("database.engine_closed")
    except Exception:
        logger.exception("database.close_error")
