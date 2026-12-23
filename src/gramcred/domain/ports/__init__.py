"""Domain ports — repository and service interfaces.

Infrastructure adapters implement these interfaces.
The domain layer depends on these abstractions, never on concrete implementations.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class AuditEvent:
    """Immutable append-only audit log entry."""

    id: str
    event_type: str
    actor: str
    summary: str
    created_at: str
    entity_type: str = ""
    entity_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BackupRecord:
    """Metadata describing a local backup snapshot."""

    id: str
    file_path: str
    sha256: str
    size_bytes: int
    schema_version: int
    created_at: str
    encrypted: bool = False
    verified: bool = False
    note: str = ""


@dataclass(frozen=True)
class RestoreReport:
    """Outcome summary produced by a backup restore operation."""

    backup_id: str
    restored_at: str
    safety_backup_id: str | None
    schema_version: int
    checksum_verified: bool
    integrity_ok: bool
    message: str


class Repository(ABC):
    """Base repository interface for persistence operations."""

    @abstractmethod
    def health_check(self) -> bool:
        """Return True if the backing store is accessible."""
        ...


class SettingsRepository(Repository, ABC):
    """Persistence port for application key-value system settings."""

    @abstractmethod
    def get(self, key: str) -> str | None:
        """Return the setting value for ``key``, or None if absent."""
        ...

    @abstractmethod
    def set(self, key: str, value: str, description: str = "") -> None:
        """Insert or update a setting value."""
        ...

    @abstractmethod
    def delete(self, key: str) -> bool:
        """Delete a setting by key. Return True if a row was removed."""
        ...

    @abstractmethod
    def list_all(self) -> dict[str, str]:
        """Return all stored settings as a key-value dictionary."""
        ...


class AuditLogger(Repository, ABC):
    """Append-only audit log port for security and data-integrity events."""

    @abstractmethod
    def record(
        self,
        event_type: str,
        actor: str,
        summary: str,
        *,
        entity_type: str = "",
        entity_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> AuditEvent:
        """Persist and return a new immutable audit event."""
        ...

    @abstractmethod
    def list_events(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        event_type: str | None = None,
    ) -> list[AuditEvent]:
        """Return audit events ordered newest-first with pagination."""
        ...


class SecretStore(ABC):
    """OS-protected secret storage port (never stores secrets in config or git)."""

    @abstractmethod
    def set_secret(self, name: str, value: bytes) -> None:
        """Store or overwrite a secret under ``name``."""
        ...

    @abstractmethod
    def get_secret(self, name: str) -> bytes | None:
        """Retrieve a secret by ``name``, or None if not found."""
        ...

    @abstractmethod
    def delete_secret(self, name: str) -> bool:
        """Delete a secret by ``name``. Return True if it existed."""
        ...

    @abstractmethod
    def has_secret(self, name: str) -> bool:
        """Return True if a secret with ``name`` exists."""
        ...


class BackupService(ABC):
    """Local backup creation, verification, and restore port."""

    @abstractmethod
    def create_backup(self, note: str = "") -> BackupRecord:
        """Create and verify a new backup snapshot."""
        ...

    @abstractmethod
    def verify_backup(self, backup_id: str) -> bool:
        """Verify checksum and structural integrity of a backup."""
        ...

    @abstractmethod
    def list_backups(self, limit: int = 50) -> list[BackupRecord]:
        """Return recorded backups ordered newest-first."""
        ...

    @abstractmethod
    def restore_backup(self, backup_id: str) -> RestoreReport:
        """Verify and restore the database from ``backup_id``."""
        ...


__all__ = [
    "AuditEvent",
    "AuditLogger",
    "BackupRecord",
    "BackupService",
    "Repository",
    "RestoreReport",
    "SecretStore",
    "SettingsRepository",
]
