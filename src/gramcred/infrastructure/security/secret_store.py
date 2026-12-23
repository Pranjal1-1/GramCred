"""OS-protected secret storage adapters.

On Windows, uses DPAPI (``crypt32.CryptProtectData`` / ``CryptUnprotectData``)
via stdlib ``ctypes`` with ``CRYPTPROTECT_UI_FORBIDDEN`` so secrets are bound
to the current Windows user account without storing plaintext on disk.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import re
import sys
import tempfile
from ctypes import wintypes
from typing import TYPE_CHECKING

import structlog

from gramcred.domain.ports import SecretStore

if TYPE_CHECKING:
    from pathlib import Path

logger = structlog.get_logger("gramcred.security.secret_store")

_SECRET_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class SecretStoreError(RuntimeError):
    """Raised when OS secret storage fails."""


def _validate_secret_name(name: str) -> str:
    """Validate secret identifier to prevent invalid or unsafe keys."""
    if not _SECRET_NAME_PATTERN.fullmatch(name) or ".." in name:
        raise ValueError(f"Invalid secret name: {name!r}")
    return name


def _secret_filename(name: str) -> str:
    """Map a validated secret name to a safe, collision-free filename on Windows."""
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()
    return f"{digest}.dpapi"


class _DataBlob(ctypes.Structure):
    """Win32 ``DATA_BLOB`` structure for DPAPI calls."""

    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_protect(data: bytes) -> bytes:
    """Encrypt bytes using Windows DPAPI tied to the current user profile."""
    if sys.platform != "win32":
        raise NotImplementedError("Windows DPAPI is only available on win32")

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DataBlob),
        wintypes.LPVOID,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    # Prefix with a version/marker byte so even empty secrets pass a non-empty
    # payload to Windows DPAPI (which rejects zero-length input with error 87).
    payload = b"\x01" + data
    buf = ctypes.create_string_buffer(payload, len(payload))
    in_blob = _DataBlob(
        cbData=len(payload),
        pbData=ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)),
    )

    out_blob = _DataBlob()
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "GramCred",
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise SecretStoreError(f"DPAPI CryptProtectData failed (error {err})")

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(encrypted: bytes) -> bytes:
    """Decrypt bytes previously protected with Windows DPAPI."""
    if sys.platform != "win32":
        raise NotImplementedError("Windows DPAPI is only available on win32")

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DataBlob),
        wintypes.LPVOID,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    buf = ctypes.create_string_buffer(encrypted, len(encrypted))
    in_blob = _DataBlob(
        cbData=len(encrypted),
        pbData=ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)),
    )
    out_blob = _DataBlob()

    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise SecretStoreError(f"DPAPI CryptUnprotectData failed (error {err})")

    try:
        unprotected = ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)

    if not unprotected or unprotected[0] != 0x01:
        raise SecretStoreError("Unexpected DPAPI payload header")
    return unprotected[1:]


class WindowsDpapiSecretStore(SecretStore):
    """Stores DPAPI-encrypted secret blobs in a dedicated local directory."""

    def __init__(self, secrets_dir: Path) -> None:
        self._secrets_dir = secrets_dir
        self._secrets_dir.mkdir(parents=True, exist_ok=True)

    def _path_for(self, name: str) -> Path:
        validated = _validate_secret_name(name)
        return self._secrets_dir / _secret_filename(validated)

    def set_secret(self, name: str, value: bytes) -> None:
        target = self._path_for(name)
        encrypted = _dpapi_protect(value)
        self._secrets_dir.mkdir(parents=True, exist_ok=True)

        fd, tmp_name = tempfile.mkstemp(dir=str(self._secrets_dir), suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(encrypted)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

        logger.info("secret_store.secret_saved", name=name)

    def get_secret(self, name: str) -> bytes | None:
        target = self._path_for(name)
        if not target.is_file():
            return None
        encrypted = target.read_bytes()
        return _dpapi_unprotect(encrypted)

    def delete_secret(self, name: str) -> bool:
        target = self._path_for(name)
        if not target.is_file():
            return False
        target.unlink()
        logger.info("secret_store.secret_deleted", name=name)
        return True

    def has_secret(self, name: str) -> bool:
        return self._path_for(name).is_file()


class InMemorySecretStore(SecretStore):
    """Non-persistent secret store intended strictly for unit tests."""

    def __init__(self) -> None:
        self._items: dict[str, bytes] = {}

    def set_secret(self, name: str, value: bytes) -> None:
        _validate_secret_name(name)
        self._items[name] = bytes(value)

    def get_secret(self, name: str) -> bytes | None:
        _validate_secret_name(name)
        return self._items.get(name)

    def delete_secret(self, name: str) -> bool:
        _validate_secret_name(name)
        return self._items.pop(name, None) is not None

    def has_secret(self, name: str) -> bool:
        _validate_secret_name(name)
        return name in self._items


def create_secret_store(data_dir: Path) -> SecretStore:
    """Create the platform-appropriate OS-protected secret store.

    Never silently downgrades to plaintext storage on unsupported platforms.
    """
    if sys.platform == "win32":
        return WindowsDpapiSecretStore(data_dir / "secrets")
    raise NotImplementedError(
        "OS-protected secret storage is currently implemented for Windows (DPAPI) only."
    )
