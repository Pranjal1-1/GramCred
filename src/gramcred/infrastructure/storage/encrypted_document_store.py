"""Encrypted local document vault blob store (Stage 13A).

Encrypts attachment bytes in memory with AES-256-GCM using the domain-separated
``vault`` sub-key derived from ``KeyManager`` (AAD = ``doc:<storage_key>``)
before writing atomically to ``<storage_key>.enc``.
"""

from __future__ import annotations

import base64
import json
import os
import re
import tempfile
from typing import TYPE_CHECKING

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from gramcred.domain.ports.enterprise import DocumentBlobStore
from gramcred.infrastructure.security.encryption import EncryptionError
from gramcred.infrastructure.storage.document_store import DEFAULT_MAX_BLOB_BYTES

if TYPE_CHECKING:
    from pathlib import Path

    from gramcred.infrastructure.security.key_manager import KeyManager

_STORAGE_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_NONCE_BYTES = 12


class EncryptedDocumentBlobStore(DocumentBlobStore):
    """Stores AES-256-GCM encrypted document blobs inside ``root_dir``."""

    encrypts_at_rest: bool = True

    def __init__(
        self,
        root_dir: Path,
        key_manager: KeyManager,
        *,
        max_bytes: int = DEFAULT_MAX_BLOB_BYTES,
    ) -> None:
        self._root_dir = root_dir.resolve()
        self._root_dir.mkdir(parents=True, exist_ok=True)
        self._key_manager = key_manager
        self._max_bytes = max_bytes

    def _resolve_path(self, storage_key: str, suffix: str) -> Path:
        if not _STORAGE_KEY_PATTERN.fullmatch(storage_key) or ".." in storage_key:
            raise ValueError(f"Invalid storage key: {storage_key!r}")
        candidate = (self._root_dir / f"{storage_key}{suffix}").resolve()
        if not candidate.is_relative_to(self._root_dir):
            raise ValueError(f"Storage key escapes vault root: {storage_key!r}")
        return candidate

    def save_blob(self, storage_key: str, content: bytes) -> int:
        if len(content) > self._max_bytes:
            raise ValueError(
                f"Document exceeds maximum allowed size ({len(content)} > {self._max_bytes} bytes)"
            )
        target = self._resolve_path(storage_key, ".enc")
        key_id, vault_key = self._key_manager.get_subkey("vault")
        nonce = os.urandom(_NONCE_BYTES)
        aad = f"doc:{storage_key}".encode("ascii")
        ct = AESGCM(vault_key).encrypt(nonce, content, aad)
        envelope = json.dumps(
            {
                "v": 1,
                "alg": "AES-256-GCM",
                "kid": key_id,
                "nonce": base64.b64encode(nonce).decode("ascii"),
                "ct": base64.b64encode(ct).decode("ascii"),
            },
            separators=(",", ":"),
        ).encode("utf-8")

        self._root_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(self._root_dir), suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(envelope)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return len(content)

    def read_blob(self, storage_key: str) -> bytes:
        target = self._resolve_path(storage_key, ".enc")
        if not target.is_file():
            raise FileNotFoundError(f"Encrypted document blob not found: {storage_key}")
        try:
            env = json.loads(target.read_text(encoding="utf-8"))
            if env.get("v") != 1 or env.get("alg") != "AES-256-GCM":
                raise EncryptionError("Unsupported document encryption envelope")
            key_id = str(env["kid"])
            _, vault_key = self._key_manager.get_subkey("vault", key_id=key_id)
            nonce = base64.b64decode(env["nonce"])
            ct = base64.b64decode(env["ct"])
            aad = f"doc:{storage_key}".encode("ascii")
            return AESGCM(vault_key).decrypt(nonce, ct, aad)
        except (InvalidTag, KeyError, ValueError, TypeError) as exc:
            raise EncryptionError(
                f"Document blob '{storage_key}' failed authentication or is corrupt"
            ) from exc

    def delete_blob(self, storage_key: str) -> bool:
        target = self._resolve_path(storage_key, ".enc")
        if not target.is_file():
            return False
        target.unlink()
        return True

    def reencrypt_blob(self, storage_key: str) -> str:
        """Re-encrypt an existing document blob under the active Root Key."""
        plaintext = self.read_blob(storage_key)
        self.save_blob(storage_key, plaintext)
        return self._key_manager.active_key_id

    def migrate_plaintext_blob(self, storage_key: str) -> bool:
        """Migrate a legacy plaintext ``.bin`` blob to authenticated ``.enc`` safely."""
        legacy = self._resolve_path(storage_key, ".bin")
        if not legacy.is_file():
            return False
        plaintext = legacy.read_bytes()
        self.save_blob(storage_key, plaintext)
        if self.read_blob(storage_key) != plaintext:
            raise EncryptionError(f"Migrated blob verification failed: {storage_key}")
        legacy.unlink()
        return True
