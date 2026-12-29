"""GramCred local SQLite database engine.

Provides crash-safe SQLite access with WAL mode, busy timeout,
atomic transaction helper, integrity verification, and versioned
migrations. Follows ADR-010 and ADR-013.
"""

from __future__ import annotations

import sqlite3
import threading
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
    from collections.abc import Callable, Iterator
    from pathlib import Path

logger = structlog.get_logger("gramcred.database")

# Current schema version — driven by migrations.py
SCHEMA_VERSION = LATEST_SCHEMA_VERSION

_HOOK_LOCK = threading.RLock()
_CONNECTION_LOCKS: dict[int, threading.RLock] = {}
_COMMIT_HOOKS: dict[int, list[Callable[[], None]]] = {}
_BATCH_DEPTH: dict[int, int] = {}
_BATCH_DIRTY: dict[int, bool] = {}


def get_connection_lock(conn: sqlite3.Connection) -> threading.RLock:
    """Return the shared re-entrant lock serializing transactions and saves on ``conn``."""
    conn_key = id(conn)
    with _HOOK_LOCK:
        lock = _CONNECTION_LOCKS.get(conn_key)
        if lock is None:
            lock = threading.RLock()
            _CONNECTION_LOCKS[conn_key] = lock
        return lock


def register_commit_hook(
    conn: sqlite3.Connection,
    callback: Callable[[], None],
) -> None:
    """Register a synchronous post-commit hook fired after top-level commits."""
    conn_key = id(conn)
    with _HOOK_LOCK:
        hooks = _COMMIT_HOOKS.setdefault(conn_key, [])
        if callback not in hooks:
            hooks.append(callback)


def unregister_commit_hook(
    conn: sqlite3.Connection,
    callback: Callable[[], None] | None = None,
) -> None:
    """Remove a registered commit hook (or all hooks for ``conn`` if None)."""
    conn_key = id(conn)
    with _HOOK_LOCK:
        if callback is None:
            _COMMIT_HOOKS.pop(conn_key, None)
            _BATCH_DEPTH.pop(conn_key, None)
            _BATCH_DIRTY.pop(conn_key, None)
            return
        hooks = _COMMIT_HOOKS.get(conn_key)
        if not hooks:
            return
        _COMMIT_HOOKS[conn_key] = [h for h in hooks if h is not callback]
        if not _COMMIT_HOOKS[conn_key]:
            _COMMIT_HOOKS.pop(conn_key, None)
            _CONNECTION_LOCKS.pop(conn_key, None)


def _fire_commit_hooks(conn: sqlite3.Connection) -> None:
    """Fire registered commit hooks outside the SQLite transaction, or defer inside a batch."""
    conn_key = id(conn)
    with _HOOK_LOCK:
        if _BATCH_DEPTH.get(conn_key, 0) > 0:
            _BATCH_DIRTY[conn_key] = True
            return
        callbacks = list(_COMMIT_HOOKS.get(conn_key, ()))
    for cb in callbacks:
        cb()


@contextmanager
def batch_commit_hooks(conn: sqlite3.Connection) -> Iterator[None]:
    """Coalesce multiple commits inside this block into one post-batch checkpoint flush.

    Even if an exception is raised partway through, any already-committed rows
    are still flushed in ``finally`` so committed state is never silently stranded.
    """
    conn_key = id(conn)
    with _HOOK_LOCK:
        _BATCH_DEPTH[conn_key] = _BATCH_DEPTH.get(conn_key, 0) + 1
    try:
        yield
    finally:
        callbacks: list[Callable[[], None]] = []
        with _HOOK_LOCK:
            depth = _BATCH_DEPTH.get(conn_key, 1) - 1
            if depth <= 0:
                _BATCH_DEPTH.pop(conn_key, None)
                if _BATCH_DIRTY.pop(conn_key, False):
                    callbacks = list(_COMMIT_HOOKS.get(conn_key, ()))
            else:
                _BATCH_DEPTH[conn_key] = depth
        for cb in callbacks:
            cb()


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
def connection_read(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Acquire the shared per-connection RLock for a standalone read query.

    Safe to nest inside ``transaction(conn)`` because ``get_connection_lock``
    returns a re-entrant ``threading.RLock``. Prevents standalone reads from
    observing uncommitted mid-transaction state or racing ``vault.save()``.
    """
    with get_connection_lock(conn):
        yield conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a block inside an explicit SQLite transaction with rollback on error."""
    conn_lock = get_connection_lock(conn)
    committed = False
    with conn_lock:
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
                committed = True
    if committed:
        _fire_commit_hooks(conn)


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
