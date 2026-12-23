"""Security infrastructure — OS secret storage and crypto adapters."""

from gramcred.infrastructure.security.aead_container import (
    CONTAINER_MAGIC,
    decrypt_container_bytes,
    encrypt_container_bytes,
    read_container_key_id,
)
from gramcred.infrastructure.security.device_identity import DeviceIdentityManager
from gramcred.infrastructure.security.encryption import AesGcmEncryptor, EncryptionError
from gramcred.infrastructure.security.key_manager import (
    KeyManager,
    KeyManagerError,
    KeyRotationResult,
    derive_subkey,
    generate_recovery_key,
    normalize_recovery_key,
)
from gramcred.infrastructure.security.password_hasher import Argon2PasswordHasher
from gramcred.infrastructure.security.secret_store import (
    InMemorySecretStore,
    WindowsDpapiSecretStore,
    create_secret_store,
)

__all__ = [
    "CONTAINER_MAGIC",
    "AesGcmEncryptor",
    "Argon2PasswordHasher",
    "DeviceIdentityManager",
    "EncryptionError",
    "InMemorySecretStore",
    "KeyManager",
    "KeyManagerError",
    "KeyRotationResult",
    "WindowsDpapiSecretStore",
    "create_secret_store",
    "decrypt_container_bytes",
    "derive_subkey",
    "encrypt_container_bytes",
    "generate_recovery_key",
    "normalize_recovery_key",
    "read_container_key_id",
]
