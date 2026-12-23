"""Unit tests for domain ID and timestamp value objects."""

from __future__ import annotations

from datetime import datetime

from gramcred.domain.value_objects import is_valid_ulid, new_id, utc_now_iso


class TestValueObjects:
    """Tests for ULID generation and canonical UTC timestamps."""

    def test_new_id_generates_unique_valid_ulids(self) -> None:
        """Generated ULIDs should be valid and unique."""
        ids = {new_id() for _ in range(100)}
        assert len(ids) == 100
        assert all(is_valid_ulid(item) for item in ids)

    def test_is_valid_ulid_rejects_invalid_strings(self) -> None:
        """Invalid inputs should return False."""
        assert not is_valid_ulid("")
        assert not is_valid_ulid("not-a-ulid")
        assert not is_valid_ulid("0" * 25)
        assert not is_valid_ulid("I" * 26)  # Invalid Crockford base32 char

    def test_utc_now_iso_is_canonical_utc(self) -> None:
        """Timestamp should be ISO-8601 UTC ending with 'Z'."""
        ts = utc_now_iso()
        assert ts.endswith("Z")
        parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        offset = parsed.utcoffset()
        assert offset is not None
        assert offset.total_seconds() == 0
