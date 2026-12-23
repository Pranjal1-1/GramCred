"""Envelope key hierarchy, Windows DPAPI wrapping, Recovery Key, and key rotation.

All encryption keys live strictly OUTSIDE the SQLite database in
``data_dir/keys/keyring.json`` (wrapped by OS DPAPI and a user-saved Recovery Key).
User login passwords never wrap the Root Key, so password changes or resets cannot
destroy access to encrypted data.
"""

from __future__ import annotations

import base64
import json
import os
import tempfile
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import structlog
from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from gramcred.domain.value_objects import new_id, utc_now_iso
from gramcred.infrastructure.security.encryption import EncryptionError

if TYPE_CHECKING:
    from pathlib import Path

    from gramcred.domain.ports import SecretStore

logger = structlog.get_logger("gramcred.security.keys")

KeyPurpose = Literal["db", "backup", "vault", "sync"]

_KEY_BYTES = 32
_SALT_BYTES = 16
_NONCE_BYTES = 12
_KEYRING_FILENAME = "keyring.json"
_KEYRING_VERSION = 1


class KeyManagerError(RuntimeError):
    """Raised when keyring initialization, unwrapping, or rotation fails."""


def generate_recovery_key() -> str:
    """Generate a high-entropy 256-bit recovery key formatted in 4-char Base32 groups."""
    raw = os.urandom(_KEY_BYTES)
    encoded = base64.b32encode(raw).decode("ascii").rstrip("=")
    return "-".join(encoded[i : i + 4] for i in range(0, len(encoded), 4))


def normalize_recovery_key(raw_key: str) -> bytes:
    """Decode and validate a user-entered formatted recovery key into 32 raw bytes."""
    compact = raw_key.strip().upper().replace("-", "").replace(" ", "")
    if not compact:
        raise ValueError("Recovery key must not be empty")
    padding = "=" * ((8 - len(compact) % 8) % 8)
    try:
        decoded = base64.b32decode(compact + padding, casefold=False)
    except Exception as exc:
        raise ValueError("Invalid recovery key format") from exc
    if len(decoded) != _KEY_BYTES:
        raise ValueError("Recovery key must decode to 32 bytes")
    return decoded


def derive_subkey(root_key: bytes, *, purpose: KeyPurpose, key_id: str) -> bytes:
    """Derive a domain-separated 256-bit sub-key using HKDF-SHA256."""
    if len(root_key) != _KEY_BYTES:
        raise ValueError("Root key must be 32 bytes")
    info = f"gramcred:v1:{purpose}:{key_id}".encode("ascii")
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=_KEY_BYTES,
        salt=None,
        info=info,
    )
    return hkdf.derive(root_key)


def _derive_recovery_kek(
    recovery_key_bytes: bytes,
    salt: bytes,
    *,
    time_cost: int,
    memory_cost: int,
    parallelism: int,
) -> bytes:
    """Derive a 256-bit KEK from the recovery key using Argon2id."""
    return hash_secret_raw(
        secret=recovery_key_bytes,
        salt=salt,
        time_cost=time_cost,
        memory_cost=memory_cost,
        parallelism=parallelism,
        hash_len=_KEY_BYTES,
        type=Type.ID,
    )


@dataclass(frozen=True)
class KeyRotationResult:
    """Summary returned after rotating the active Root Key."""

    previous_key_id: str
    new_key_id: str
    recovery_key: str
    retained_key_ids: tuple[str, ...]


class KeyManager:
    """Manages versioned envelope Root Keys wrapped by DPAPI and Recovery Key."""

    def __init__(
        self,
        keys_dir: Path,
        secret_store: SecretStore,
        *,
        kdf_time_cost: int = 3,
        kdf_memory_cost: int = 65536,
        kdf_parallelism: int = 4,
    ) -> None:
        self._keys_dir = keys_dir
        self._keys_dir.mkdir(parents=True, exist_ok=True)
        self._keyring_path = self._keys_dir / _KEYRING_FILENAME
        self._secret_store = secret_store
        self._kdf_time_cost = kdf_time_cost
        self._kdf_memory_cost = kdf_memory_cost
        self._kdf_parallelism = kdf_parallelism

    @property
    def keyring_path(self) -> Path:
        return self._keyring_path

    @property
    def is_initialized(self) -> bool:
        return self._keyring_path.is_file()

    @property
    def active_key_id(self) -> str:
        data = self._load_keyring()
        return str(data["active_key_id"])

    def list_key_ids(self) -> list[str]:
        data = self._load_keyring()
        return [str(entry["key_id"]) for entry in data["keys"]]

    def initialize(self, recovery_key: str | None = None) -> tuple[str, str]:
        """Initialize a new keyring if absent, returning ``(active_key_id, recovery_key)``."""
        if self._keyring_path.is_file():
            raise KeyManagerError("Keyring is already initialized")

        recovery_display = recovery_key if recovery_key is not None else generate_recovery_key()
        recovery_bytes = normalize_recovery_key(recovery_display)

        key_id = new_id()
        root_key = os.urandom(_KEY_BYTES)
        entry = self._wrap_new_key(key_id, root_key, recovery_bytes)

        keyring = {
            "v": _KEYRING_VERSION,
            "active_key_id": key_id,
            "keys": [entry],
        }
        self._write_keyring_atomic(keyring)
        logger.info("keys.initialized", key_id=key_id)
        return key_id, recovery_display

    def get_root_key(self, key_id: str | None = None) -> tuple[str, bytes]:
        """Load a Root Key via the OS-protected ``SecretStore`` (DPAPI on Windows)."""
        keyring = self._load_keyring()
        target_id = key_id or str(keyring["active_key_id"])
        entry = self._find_entry(keyring, target_id)
        secret_name = str(entry["dpapi_secret_name"])
        root_key = self._secret_store.get_secret(secret_name)
        if root_key is None or len(root_key) != _KEY_BYTES:
            raise KeyManagerError(
                f"OS-protected Root Key '{target_id}' is unavailable; use recovery key."
            )
        return target_id, root_key

    def get_subkey(
        self,
        purpose: KeyPurpose,
        *,
        key_id: str | None = None,
    ) -> tuple[str, bytes]:
        """Derive a domain-separated sub-key for ``purpose``."""
        resolved_id, root_key = self.get_root_key(key_id)
        return resolved_id, derive_subkey(root_key, purpose=purpose, key_id=resolved_id)

    def unlock_with_recovery_key(
        self,
        recovery_key: str,
        *,
        key_id: str | None = None,
    ) -> tuple[str, bytes]:
        """Unwrap a Root Key strictly from its Argon2id+AES-256-GCM recovery slot."""
        recovery_bytes = normalize_recovery_key(recovery_key)
        keyring = self._load_keyring()
        target_id = key_id or str(keyring["active_key_id"])
        entry = self._find_entry(keyring, target_id)
        return target_id, self._unwrap_recovery_slot(entry, recovery_bytes)

    def rewrap_dpapi_with_recovery_key(self, recovery_key: str) -> int:
        """Restore missing/corrupt DPAPI secret slots using the user's Recovery Key."""
        recovery_bytes = normalize_recovery_key(recovery_key)
        keyring = self._load_keyring()
        restored = 0
        for entry in keyring["keys"]:
            root_key = self._unwrap_recovery_slot(entry, recovery_bytes)
            self._secret_store.set_secret(str(entry["dpapi_secret_name"]), root_key)
            restored += 1
        logger.info("keys.dpapi_restored_from_recovery", restored_keys=restored)
        return restored

    def rotate_root_key(self, recovery_key: str | None = None) -> KeyRotationResult:
        """Generate and activate a new Root Key while retaining older keys for decryption."""
        keyring = self._load_keyring()
        previous_id = str(keyring["active_key_id"])

        recovery_display = recovery_key if recovery_key is not None else generate_recovery_key()
        recovery_bytes = normalize_recovery_key(recovery_display)

        new_key_id = new_id()
        new_root_key = os.urandom(_KEY_BYTES)
        new_entry = self._wrap_new_key(new_key_id, new_root_key, recovery_bytes)

        updated_keys = [*keyring["keys"], new_entry]
        updated_keyring = {
            "v": _KEYRING_VERSION,
            "active_key_id": new_key_id,
            "keys": updated_keys,
        }
        self._write_keyring_atomic(updated_keyring)
        logger.info("keys.rotated", previous_key_id=previous_id, new_key_id=new_key_id)

        return KeyRotationResult(
            previous_key_id=previous_id,
            new_key_id=new_key_id,
            recovery_key=recovery_display,
            retained_key_ids=tuple(str(e["key_id"]) for e in updated_keys),
        )

    def _wrap_new_key(
        self,
        key_id: str,
        root_key: bytes,
        recovery_bytes: bytes,
    ) -> dict[str, Any]:
        dpapi_name = f"keyring.rk.{key_id}"
        self._secret_store.set_secret(dpapi_name, root_key)

        salt = os.urandom(_SALT_BYTES)
        nonce = os.urandom(_NONCE_BYTES)
        kek = _derive_recovery_kek(
            recovery_bytes,
            salt,
            time_cost=self._kdf_time_cost,
            memory_cost=self._kdf_memory_cost,
            parallelism=self._kdf_parallelism,
        )
        aad = f"recovery:{key_id}".encode("ascii")
        ct = AESGCM(kek).encrypt(nonce, root_key, aad)

        return {
            "key_id": key_id,
            "created_at": utc_now_iso(),
            "dpapi_secret_name": dpapi_name,
            "recovery_slot": {
                "alg": "AES-256-GCM",
                "kdf": "argon2id",
                "time_cost": self._kdf_time_cost,
                "memory_cost": self._kdf_memory_cost,
                "parallelism": self._kdf_parallelism,
                "salt_b64": base64.b64encode(salt).decode("ascii"),
                "nonce_b64": base64.b64encode(nonce).decode("ascii"),
                "ct_b64": base64.b64encode(ct).decode("ascii"),
            },
        }

    @staticmethod
    def _unwrap_recovery_slot(entry: dict[str, Any], recovery_bytes: bytes) -> bytes:
        key_id = str(entry["key_id"])
        slot = entry["recovery_slot"]
        try:
            salt = base64.b64decode(slot["salt_b64"])
            nonce = base64.b64decode(slot["nonce_b64"])
            ct = base64.b64decode(slot["ct_b64"])
            kek = _derive_recovery_kek(
                recovery_bytes,
                salt,
                time_cost=int(slot["time_cost"]),
                memory_cost=int(slot["memory_cost"]),
                parallelism=int(slot["parallelism"]),
            )
            aad = f"recovery:{key_id}".encode("ascii")
            return AESGCM(kek).decrypt(nonce, ct, aad)
        except (InvalidTag, KeyError, ValueError, TypeError) as exc:
            raise EncryptionError(
                f"Recovery key failed to unlock Root Key '{key_id}'"
            ) from exc

    def _load_keyring(self) -> dict[str, Any]:
        if not self._keyring_path.is_file():
            raise KeyManagerError("Keyring is not initialized")
        try:
            data: dict[str, Any] = json.loads(self._keyring_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise KeyManagerError("Keyring file is corrupt or unreadable") from exc
        if data.get("v") != _KEYRING_VERSION or "active_key_id" not in data or "keys" not in data:
            raise KeyManagerError("Unsupported or malformed keyring format")
        return data

    @staticmethod
    def _find_entry(keyring: dict[str, Any], key_id: str) -> dict[str, Any]:
        for entry in keyring["keys"]:
            if str(entry.get("key_id")) == key_id:
                result: dict[str, Any] = entry
                return result
        raise KeyManagerError(f"Unknown key ID in keyring: {key_id}")

    def _write_keyring_atomic(self, keyring: dict[str, Any]) -> None:
        self._keys_dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(keyring, indent=2, sort_keys=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(self._keys_dir), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self._keyring_path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
