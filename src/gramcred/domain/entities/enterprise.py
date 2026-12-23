"""Enterprise, revision history, officer assignment, and document domain entities.

No framework dependencies. Enforces soft-archival and immutable revision history
per docs/02_SRS.md (FR-003, FR-015, FR-025) and docs/04_DATA_AND_DATABASE_DESIGN.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class EnterpriseStatus(StrEnum):
    """Lifecycle status for an enterprise record."""

    ACTIVE = "active"
    INACTIVE = "inactive"
    ARCHIVED = "archived"


class RevisionChangeType(StrEnum):
    """Type of recorded enterprise mutation."""

    CREATED = "created"
    UPDATED = "updated"
    ARCHIVED = "archived"
    RESTORED = "restored"


class EnterpriseError(Exception):
    """Base error for enterprise management workflows."""


class EnterpriseNotFoundError(EnterpriseError):
    """Raised when a requested enterprise record does not exist."""


class VersionConflictError(EnterpriseError):
    """Raised when an update targets a stale enterprise version."""


class DocumentIntegrityError(EnterpriseError):
    """Raised when a stored document fails SHA-256 checksum verification."""


@dataclass(frozen=True)
class Enterprise:
    """Rural micro-enterprise master record."""

    id: str
    code: str
    name: str
    created_at: str
    updated_at: str
    sector: str = ""
    village: str = ""
    district: str = ""
    state: str = ""
    country: str = "India"
    owner_name: str = ""
    phone: str = ""
    notes: str = ""
    status: EnterpriseStatus = EnterpriseStatus.ACTIVE
    version: int = 1
    archived_at: str | None = None

    def to_snapshot(self) -> dict[str, Any]:
        """Serialize mutable business state for immutable revision history."""
        return {
            "code": self.code,
            "name": self.name,
            "sector": self.sector,
            "village": self.village,
            "district": self.district,
            "state": self.state,
            "country": self.country,
            "owner_name": self.owner_name,
            "phone": self.phone,
            "notes": self.notes,
            "status": self.status.value,
            "version": self.version,
            "archived_at": self.archived_at,
        }


@dataclass(frozen=True)
class EnterpriseRevision:
    """Immutable snapshot capturing a change to an enterprise record."""

    id: str
    enterprise_id: str
    version: int
    change_type: RevisionChangeType
    changed_by: str
    summary: str
    created_at: str
    snapshot: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class OfficerAssignment:
    """Assignment linking a user (e.g., field officer) to an enterprise."""

    id: str
    enterprise_id: str
    user_id: str
    role_label: str
    assigned_by: str
    assigned_at: str
    unassigned_at: str | None = None

    @property
    def is_active(self) -> bool:
        """Return True if the assignment is currently active."""
        return self.unassigned_at is None


@dataclass(frozen=True)
class DocumentRecord:
    """Metadata for an enterprise attachment stored in the document vault."""

    id: str
    enterprise_id: str
    filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    storage_key: str
    uploaded_by: str
    created_at: str
    encrypted: bool = False
    archived_at: str | None = None


__all__ = [
    "DocumentIntegrityError",
    "DocumentRecord",
    "Enterprise",
    "EnterpriseError",
    "EnterpriseNotFoundError",
    "EnterpriseRevision",
    "EnterpriseStatus",
    "OfficerAssignment",
    "RevisionChangeType",
    "VersionConflictError",
]
