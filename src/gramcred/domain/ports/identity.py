"""Domain ports for authentication, RBAC, sessions, MFA, and device identity."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from gramcred.domain.ports import Repository

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import Device, Role, Session, User


class PasswordHasher(ABC):
    """Port for adaptive memory-hard password hashing (Argon2id)."""

    @abstractmethod
    def hash_password(self, password: str) -> str:
        """Hash a plaintext password and return the encoded hash string."""
        ...

    @abstractmethod
    def verify_password(self, password: str, password_hash: str) -> bool:
        """Verify ``password`` against ``password_hash``."""
        ...

    @abstractmethod
    def needs_rehash(self, password_hash: str) -> bool:
        """Return True if ``password_hash`` should be upgraded to current parameters."""
        ...


class MfaProvider(ABC):
    """Pluggable MFA verification interface for cloud-capable accounts."""

    @property
    @abstractmethod
    def method_name(self) -> str:
        """Identifier for the MFA method (e.g., ``totp``)."""
        ...

    @abstractmethod
    def is_enrolled(self, user_id: str) -> bool:
        """Return True if ``user_id`` has MFA enrolled with this provider."""
        ...

    @abstractmethod
    def verify_code(self, user_id: str, code: str) -> bool:
        """Verify a second-factor challenge code for ``user_id``."""
        ...


class UserRepository(Repository, ABC):
    """Persistence port for user accounts and role assignments."""

    @abstractmethod
    def create(self, user: User) -> None:
        """Persist a new user and its assigned roles."""
        ...

    @abstractmethod
    def get_by_id(self, user_id: str) -> User | None:
        """Fetch a user by ID, or None if not found."""
        ...

    @abstractmethod
    def get_by_username(self, username: str) -> User | None:
        """Fetch a user by unique username (case-insensitive), or None."""
        ...

    @abstractmethod
    def update_password_hash(self, user_id: str, password_hash: str, updated_at: str) -> None:
        """Update a user's password hash."""
        ...

    @abstractmethod
    def set_roles(self, user_id: str, roles: frozenset[Role], assigned_at: str) -> None:
        """Replace a user's assigned roles atomically."""
        ...

    @abstractmethod
    def count_users(self) -> int:
        """Return the total number of registered users."""
        ...

    @abstractmethod
    def list_users(self, *, limit: int = 100, offset: int = 0) -> list[User]:
        """List users with pagination."""
        ...


class DeviceRepository(Repository, ABC):
    """Persistence port for registered trusted devices."""

    @abstractmethod
    def register(self, device: Device) -> None:
        """Store a newly registered device."""
        ...

    @abstractmethod
    def get_by_id(self, device_id: str) -> Device | None:
        """Return a device by ID, or None."""
        ...

    @abstractmethod
    def list_devices(self) -> list[Device]:
        """Return all registered devices ordered newest-first."""
        ...

    @abstractmethod
    def revoke(self, device_id: str, revoked_at: str) -> bool:
        """Mark a device revoked and untrusted. Return True if updated."""
        ...

    @abstractmethod
    def touch_last_seen(self, device_id: str, seen_at: str) -> None:
        """Update the last-seen UTC timestamp for a device."""
        ...


class SessionRepository(Repository, ABC):
    """Persistence port for hashed opaque access/refresh sessions."""

    @abstractmethod
    def create(self, session: Session) -> None:
        """Persist a new session."""
        ...

    @abstractmethod
    def get_by_token_hash(self, token_hash: str) -> Session | None:
        """Look up a session by hashed access token."""
        ...

    @abstractmethod
    def get_by_refresh_hash(self, refresh_token_hash: str) -> Session | None:
        """Look up a session by hashed refresh token."""
        ...

    @abstractmethod
    def rotate(
        self,
        session_id: str,
        *,
        new_token_hash: str,
        new_refresh_token_hash: str,
        expires_at: str,
        refresh_expires_at: str,
    ) -> bool:
        """Rotate session token hashes if the session is still active."""
        ...

    @abstractmethod
    def revoke(self, session_id: str, revoked_at: str) -> bool:
        """Revoke a single session."""
        ...

    @abstractmethod
    def revoke_all_for_user(self, user_id: str, revoked_at: str) -> int:
        """Revoke all active sessions for a user and return count revoked."""
        ...

    @abstractmethod
    def revoke_all_for_device(self, device_id: str, revoked_at: str) -> int:
        """Revoke all active sessions on a device and return count revoked."""
        ...


class LoginAttemptTracker(Repository, ABC):
    """Persistence port for layered per-account/per-device throttling."""

    @abstractmethod
    def record_attempt(
        self,
        *,
        attempt_id: str,
        username: str,
        device_id: str,
        succeeded: bool,
        attempted_at: str,
    ) -> None:
        """Record a login attempt outcome."""
        ...

    @abstractmethod
    def recent_failures(self, username: str, since_iso: str) -> int:
        """Count failed attempts for ``username`` since ``since_iso``."""
        ...

    @abstractmethod
    def recent_device_failures(self, device_id: str, since_iso: str) -> int:
        """Count failed attempts from ``device_id`` since ``since_iso``."""
        ...

    @abstractmethod
    def latest_failure_at(self, username: str) -> str | None:
        """Return the UTC timestamp of the most recent failed attempt for ``username``."""
        ...

    @abstractmethod
    def latest_device_failure_at(self, device_id: str) -> str | None:
        """Return the UTC timestamp of the most recent failed attempt from ``device_id``."""
        ...


__all__ = [
    "DeviceRepository",
    "LoginAttemptTracker",
    "MfaProvider",
    "PasswordHasher",
    "SessionRepository",
    "UserRepository",
]
