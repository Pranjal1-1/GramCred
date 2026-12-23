"""Unit tests for OS-protected and in-memory secret stores."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest

from gramcred.infrastructure.security import (
    InMemorySecretStore,
    WindowsDpapiSecretStore,
    create_secret_store,
)

if TYPE_CHECKING:
    from pathlib import Path


class TestInMemorySecretStore:
    """Contract tests for InMemorySecretStore."""

    def test_crud_cycle(self) -> None:
        store = InMemorySecretStore()
        assert not store.has_secret("device.key")
        assert store.get_secret("device.key") is None

        store.set_secret("device.key", b"super-secret")
        assert store.has_secret("device.key")
        assert store.get_secret("device.key") == b"super-secret"

        store.set_secret("device.key", b"rotated-secret")
        assert store.get_secret("device.key") == b"rotated-secret"

        assert store.delete_secret("device.key") is True
        assert store.delete_secret("device.key") is False
        assert not store.has_secret("device.key")

    @pytest.mark.parametrize(
        "bad_name",
        ["", "../escape", "a/b", "a\\b", ".hidden", "bad name", "a..b"],
    )
    def test_rejects_unsafe_secret_names(self, bad_name: str) -> None:
        store = InMemorySecretStore()
        with pytest.raises(ValueError, match="Invalid secret name"):
            store.set_secret(bad_name, b"x")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DPAPI is win32-only")
class TestWindowsDpapiSecretStore:
    """Round-trip tests for native Windows DPAPI secret storage."""

    def test_dpapi_encrypts_and_round_trips(self, tmp_path: Path) -> None:
        store = WindowsDpapiSecretStore(tmp_path / "secrets")
        plaintext = b"gramcred-device-private-key-material"

        store.set_secret("device.private_key", plaintext)
        assert store.has_secret("device.private_key")
        assert store.get_secret("device.private_key") == plaintext

        # Verify plaintext is not written to disk.
        files = list((tmp_path / "secrets").iterdir())
        assert len(files) == 1
        raw_bytes = files[0].read_bytes()
        assert plaintext not in raw_bytes

        # Delete removes file cleanly.
        assert store.delete_secret("device.private_key") is True
        assert store.get_secret("device.private_key") is None
        assert store.delete_secret("device.private_key") is False

    def test_dpapi_handles_empty_secret(self, tmp_path: Path) -> None:
        store = WindowsDpapiSecretStore(tmp_path / "secrets")
        store.set_secret("empty.key", b"")
        assert store.get_secret("empty.key") == b""

    def test_create_secret_store_returns_dpapi_on_windows(self, tmp_path: Path) -> None:
        store = create_secret_store(tmp_path)
        assert isinstance(store, WindowsDpapiSecretStore)
