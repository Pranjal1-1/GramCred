"""Client-side authenticated encryption using AES-256-GCM (ADR-005).

Uses vetted ``cryptography.hazmat.primitives.ciphers.aead.AESGCM`` with a unique
96-bit random nonce per message and optional associated data (AAD) bound to
record metadata (e.g., sync ``event_id``) to prevent ciphertext swapping.
"""

from __future__ import annotations

import base64
import json
import os
from typing import TYPE_CHECKING

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

if TYPE_CHECKING:
    from gramcred.domain.ports import SecretStore

_KEY_BYTES = 32  # 256-bit
_NONCE_BYTES = 12  # 96-bit GCM standard nonce
_WORKSPACE_KEY_SECRET_NAME = "crypto.workspace.aes256_key"


class EncryptionError(RuntimeError):
    """Raised when authenticated decryption fails or ciphertext is tampered."""


class AesGcmEncryptor:
    """Envelope-ready AES-256-GCM authenticated encryption helper."""

    def __init__(self, key: bytes) -> None:
        if len(key) != _KEY_BYTES:
            raise ValueError(f"AES-256-GCM key must be exactly {_KEY_BYTES} bytes")
        self._aead = AESGCM(key)

    @classmethod
    def from_secret_store(cls, secret_store: SecretStore) -> AesGcmEncryptor:
        """Load the workspace key from ``SecretStore``, generating it on first use."""
        key = secret_store.get_secret(_WORKSPACE_KEY_SECRET_NAME)
        if key is None:
            key = os.urandom(_KEY_BYTES)
            secret_store.set_secret(_WORKSPACE_KEY_SECRET_NAME, key)
        return cls(key)

    def encrypt_bytes(self, plaintext: bytes, *, aad: bytes = b"") -> str:
        """Encrypt bytes and return a base64-encoded JSON envelope."""
        nonce = os.urandom(_NONCE_BYTES)
        ciphertext = self._aead.encrypt(nonce, plaintext, aad or None)
        envelope = {
            "alg": "AES-256-GCM",
            "v": 1,
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "ct": base64.b64encode(ciphertext).decode("ascii"),
        }
        return json.dumps(envelope, separators=(",", ":"))

    def decrypt_bytes(self, envelope_json: str, *, aad: bytes = b"") -> bytes:
        """Verify tag and decrypt an AES-256-GCM envelope."""
        try:
            env = json.loads(envelope_json)
            if env.get("alg") != "AES-256-GCM" or env.get("v") != 1:
                raise EncryptionError("Unsupported encryption envelope")
            nonce = base64.b64decode(env["nonce"])
            ciphertext = base64.b64decode(env["ct"])
            return self._aead.decrypt(nonce, ciphertext, aad or None)
        except (InvalidTag, KeyError, ValueError, TypeError) as exc:
            raise EncryptionError("Encrypted payload failed authentication or is corrupt") from exc
