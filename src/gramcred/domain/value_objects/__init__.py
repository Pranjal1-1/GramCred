"""Domain value objects and canonical primitives.

No framework dependencies. Provides globally unique offline-safe IDs
(ULID) and canonical UTC timestamps per docs/04_DATA_AND_DATABASE_DESIGN.md.
"""

from __future__ import annotations

from datetime import UTC, datetime

from ulid import ULID


def new_id() -> str:
    """Generate a new globally unique, lexicographically sortable ULID string."""
    return str(ULID())


def is_valid_ulid(value: str) -> bool:
    """Return True if ``value`` is a valid 26-character ULID string."""
    if not isinstance(value, str) or len(value) != 26:
        return False
    try:
        ULID.from_str(value)
    except ValueError:
        return False
    return True


def utc_now_iso() -> str:
    """Return the current UTC timestamp in canonical ISO-8601 format."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


__all__ = ["is_valid_ulid", "new_id", "utc_now_iso"]
