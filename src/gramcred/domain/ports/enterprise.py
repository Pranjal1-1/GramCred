"""Domain ports for enterprise management, assignments, history, and documents."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from gramcred.domain.ports import Repository

if TYPE_CHECKING:
    from gramcred.domain.entities.enterprise import (
        DocumentRecord,
        Enterprise,
        EnterpriseRevision,
        EnterpriseStatus,
        OfficerAssignment,
    )


class EnterpriseRepository(Repository, ABC):
    """Persistence port for enterprises and their immutable revision history."""

    @abstractmethod
    def create(self, enterprise: Enterprise, revision: EnterpriseRevision) -> None:
        """Persist a new enterprise and its initial revision atomically."""
        ...

    @abstractmethod
    def get_by_id(self, enterprise_id: str) -> Enterprise | None:
        """Fetch an enterprise by ID, or None if not found."""
        ...

    @abstractmethod
    def get_by_code(self, code: str) -> Enterprise | None:
        """Fetch an enterprise by unique business code, or None."""
        ...

    @abstractmethod
    def update(self, enterprise: Enterprise, revision: EnterpriseRevision) -> None:
        """Persist an updated enterprise and append its revision atomically."""
        ...

    @abstractmethod
    def list_enterprises(
        self,
        *,
        search: str | None = None,
        status: EnterpriseStatus | None = None,
        sector: str | None = None,
        sort: str = "name",
        limit: int = 100,
        offset: int = 0,
    ) -> list[Enterprise]:
        """Search and filter enterprises with deterministic sorting and pagination."""
        ...

    @abstractmethod
    def count_enterprises(
        self,
        *,
        search: str | None = None,
        status: EnterpriseStatus | None = None,
        sector: str | None = None,
    ) -> int:
        """Count enterprises matching the given filters."""
        ...

    @abstractmethod
    def count_by_status(self) -> dict[str, int]:
        """Return exact enterprise counts grouped by status value."""
        ...

    @abstractmethod
    def list_sectors(self) -> list[str]:
        """Return distinct non-empty enterprise sectors ordered case-insensitively."""
        ...

    @abstractmethod
    def list_revisions(
        self,
        enterprise_id: str,
        *,
        limit: int = 100,
    ) -> list[EnterpriseRevision]:
        """Return revision history ordered newest-first."""
        ...


class AssignmentRepository(Repository, ABC):
    """Persistence port for officer-to-enterprise assignments."""

    @abstractmethod
    def assign(self, assignment: OfficerAssignment) -> None:
        """Record a new officer assignment."""
        ...

    @abstractmethod
    def unassign(self, assignment_id: str, unassigned_at: str) -> bool:
        """Soft-close an active assignment. Return True if updated."""
        ...

    @abstractmethod
    def get_active_assignment(
        self,
        enterprise_id: str,
        user_id: str,
    ) -> OfficerAssignment | None:
        """Return the active assignment for ``(enterprise_id, user_id)``, if any."""
        ...

    @abstractmethod
    def list_assignments(
        self,
        enterprise_id: str,
        *,
        include_inactive: bool = False,
    ) -> list[OfficerAssignment]:
        """List assignments for an enterprise."""
        ...


class DocumentRepository(Repository, ABC):
    """Persistence port for enterprise document vault metadata."""

    @abstractmethod
    def add(self, document: DocumentRecord) -> None:
        """Persist metadata for a newly attached document."""
        ...

    @abstractmethod
    def get_by_id(self, document_id: str) -> DocumentRecord | None:
        """Fetch document metadata by ID, or None."""
        ...

    @abstractmethod
    def list_for_enterprise(
        self,
        enterprise_id: str,
        *,
        include_archived: bool = False,
    ) -> list[DocumentRecord]:
        """List documents attached to an enterprise ordered newest-first."""
        ...

    @abstractmethod
    def archive(self, document_id: str, archived_at: str) -> bool:
        """Soft-archive a document record."""
        ...


class DocumentBlobStore(ABC):
    """Safe blob storage port for enterprise document bytes."""

    @abstractmethod
    def save_blob(self, storage_key: str, content: bytes) -> int:
        """Persist bytes atomically under ``storage_key`` and return size in bytes."""
        ...

    @abstractmethod
    def read_blob(self, storage_key: str) -> bytes:
        """Read and return raw bytes stored under ``storage_key``."""
        ...

    @abstractmethod
    def delete_blob(self, storage_key: str) -> bool:
        """Remove a blob if present. Return True if deleted."""
        ...


__all__ = [
    "AssignmentRepository",
    "DocumentBlobStore",
    "DocumentRepository",
    "EnterpriseRepository",
]
