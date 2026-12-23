"""Argon2id password hasher adapter using ``argon2-cffi``."""

from __future__ import annotations

from argon2 import PasswordHasher as _Argon2Hasher
from argon2 import Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from gramcred.domain.ports.identity import PasswordHasher


class Argon2PasswordHasher(PasswordHasher):
    """Memory-hard Argon2id password hasher per docs/07_SECURITY_ARCHITECTURE.md."""

    def __init__(
        self,
        *,
        time_cost: int = 3,
        memory_cost: int = 65536,  # 64 MiB
        parallelism: int = 4,
    ) -> None:
        self._hasher = _Argon2Hasher(
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
            type=Type.ID,
        )

    def hash_password(self, password: str) -> str:
        """Hash a plaintext password using Argon2id."""
        if not password:
            raise ValueError("Password must not be empty")
        return self._hasher.hash(password)

    def verify_password(self, password: str, password_hash: str) -> bool:
        """Verify ``password`` against an Argon2id encoded hash."""
        if not password or not password_hash:
            return False
        try:
            return self._hasher.verify(password_hash, password)
        except (VerifyMismatchError, InvalidHashError, VerificationError):
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        """Return True if ``password_hash`` uses weaker parameters than configured."""
        try:
            return self._hasher.check_needs_rehash(password_hash)
        except InvalidHashError:
            return True
