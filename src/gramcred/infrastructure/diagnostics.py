"""Secret-free support diagnostics and system health snapshot generator."""

from __future__ import annotations

import platform
import sys
from typing import TYPE_CHECKING, Any

from gramcred import __app_name__, __version__
from gramcred.infrastructure.database.engine import (
    check_integrity,
    connection_read,
    get_schema_version,
)
from gramcred.infrastructure.database.migrations import LATEST_SCHEMA_VERSION

if TYPE_CHECKING:
    import sqlite3


def _safe_count(conn: sqlite3.Connection, table_name: str, where_sql: str = "") -> int:
    allowed_tables = {
        "users",
        "devices",
        "enterprises",
        "transactions",
        "backups",
        "sync_events",
        "sync_conflicts",
        "audit_events",
        "reports",
    }
    if table_name not in allowed_tables:
        raise ValueError(f"Unsupported diagnostic table: {table_name}")
    query = f"SELECT COUNT(*) FROM {table_name}"
    if where_sql:
        query = f"{query} WHERE {where_sql}"
    with connection_read(conn):
        row = conn.execute(query).fetchone()
    return int(row[0]) if row is not None else 0


def collect_diagnostics(conn: sqlite3.Connection) -> dict[str, Any]:
    """Collect a sanitized system health report containing NO secrets or financial data."""
    with connection_read(conn):
        integrity = check_integrity(conn)
        schema_version = get_schema_version(conn)
        return {
            "app": __app_name__,
            "version": __version__,
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "database": {
                "schema_version": schema_version,
                "latest_schema_version": LATEST_SCHEMA_VERSION,
                "integrity_ok": integrity.ok,
                "foreign_key_violations": integrity.foreign_key_violations,
            },
            "counts": {
                "users": _safe_count(conn, "users"),
                "devices": _safe_count(conn, "devices"),
                "enterprises": _safe_count(conn, "enterprises"),
                "transactions": _safe_count(conn, "transactions"),
                "backups": _safe_count(conn, "backups"),
                "sync_pending": _safe_count(conn, "sync_events", "sync_state IN ('pending', 'retry')"),
                "sync_conflicts_open": _safe_count(conn, "sync_conflicts", "status = 'open'"),
                "audit_events": _safe_count(conn, "audit_events"),
                "reports": _safe_count(conn, "reports"),
            },
        }
