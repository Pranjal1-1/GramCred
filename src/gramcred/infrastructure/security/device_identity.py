"""Local device identity and Ed25519 asymmetric key management.

Private keys are stored strictly via ``SecretStore`` (Windows DPAPI in production),
never written in plaintext to the database or config files. Public keys and device
metadata live in the ``devices`` table.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from gramcred.domain.entities.identity import Device
from gramcred.domain.value_objects import new_id, utc_now_iso

if TYPE_CHECKING:
    from gramcred.domain.ports import SecretStore
    from gramcred.domain.ports.identity import DeviceRepository

logger = structlog.get_logger("gramcred.security.device_identity")

_DEVICE_ID_SECRET_NAME = "device.identity.id"
_DEVICE_PRIVATE_KEY_SECRET_NAME = "device.identity.ed25519_private_key"


class DeviceIdentityManager:
    """Manages this installation's unique Ed25519 device identity."""

    def __init__(
        self,
        device_repo: DeviceRepository,
        secret_store: SecretStore,
    ) -> None:
        self._device_repo = device_repo
        self._secret_store = secret_store

    def ensure_device(self, device_name: str = "GramCred Desktop") -> Device:
        """Return the existing local device or generate and register a new one."""
        existing_id_bytes = self._secret_store.get_secret(_DEVICE_ID_SECRET_NAME)
        if existing_id_bytes is not None:
            existing_id = existing_id_bytes.decode("utf-8")
            device = self._device_repo.get_by_id(existing_id)
            if device is not None:
                return device

        private_key = Ed25519PrivateKey.generate()
        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        public_pem = (
            private_key.public_key()
            .public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            .decode("ascii")
        )

        now = utc_now_iso()
        device = Device(
            id=new_id(),
            name=device_name,
            public_key_pem=public_pem,
            key_algorithm="Ed25519",
            is_trusted=True,
            revoked_at=None,
            last_seen_at=now,
            created_at=now,
        )

        # Store private key inside OS-protected SecretStore before registering metadata.
        self._secret_store.set_secret(_DEVICE_PRIVATE_KEY_SECRET_NAME, private_pem)
        self._secret_store.set_secret(_DEVICE_ID_SECRET_NAME, device.id.encode("utf-8"))
        self._device_repo.register(device)

        logger.info("device_identity.registered", device_id=device.id, algorithm="Ed25519")
        return device

    def sign(self, message: bytes) -> bytes:
        """Sign ``message`` with this device's Ed25519 private key."""
        private_pem = self._secret_store.get_secret(_DEVICE_PRIVATE_KEY_SECRET_NAME)
        if private_pem is None:
            raise RuntimeError("Device private key is not initialized")
        loaded = serialization.load_pem_private_key(private_pem, password=None)
        if not isinstance(loaded, Ed25519PrivateKey):
            raise RuntimeError("Stored device private key is not Ed25519")
        return loaded.sign(message)

    @staticmethod
    def verify_signature(public_key_pem: str, message: bytes, signature: bytes) -> bool:
        """Verify an Ed25519 signature against a registered device's public key."""
        try:
            loaded = serialization.load_pem_public_key(public_key_pem.encode("ascii"))
            if not isinstance(loaded, Ed25519PublicKey):
                return False
            loaded.verify(signature, message)
            return True
        except (InvalidSignature, ValueError):
            return False
