"""Application service for enterprise CRUD, history, assignments, and documents.

Enforces RBAC permissions on every operation, maintains immutable versioned
revision history (no silent overwrites), and records append-only audit events.
"""

from __future__ import annotations

import hashlib
import hmac
import ntpath
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import structlog

from gramcred.domain.entities.enterprise import (
    DocumentIntegrityError,
    DocumentRecord,
    Enterprise,
    EnterpriseNotFoundError,
    EnterpriseRevision,
    EnterpriseStatus,
    OfficerAssignment,
    RevisionChangeType,
    VersionConflictError,
)
from gramcred.domain.entities.identity import AuthorizationError, Permission
from gramcred.domain.value_objects import new_id, utc_now_iso

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.domain.ports import AuditLogger
    from gramcred.domain.ports.enterprise import (
        AssignmentRepository,
        DocumentBlobStore,
        DocumentRepository,
        EnterpriseRepository,
    )

logger = structlog.get_logger("gramcred.enterprise")


@dataclass(frozen=True)
class EnterprisePageResult:
    """Bounded SQL-paginated enterprise query result with exact total count."""

    items: tuple[Enterprise, ...]
    total_count: int
    page: int
    page_size: int


def _sanitize_filename(filename: str) -> str:
    """Strip directory components so display filenames cannot contain traversal paths."""
    base = ntpath.basename(filename.strip()).strip()
    if not base or base in {".", ".."}:
        raise ValueError(f"Invalid document filename: {filename!r}")
    return base


class EnterpriseService:
    """Coordinates enterprise lifecycle, officer assignments, and document vault."""

    def __init__(
        self,
        *,
        enterprise_repo: EnterpriseRepository,
        assignment_repo: AssignmentRepository,
        document_repo: DocumentRepository,
        blob_store: DocumentBlobStore,
        audit_logger: AuditLogger,
    ) -> None:
        self._enterprise_repo = enterprise_repo
        self._assignment_repo = assignment_repo
        self._document_repo = document_repo
        self._blob_store = blob_store
        self._audit_logger = audit_logger

    def create_enterprise(
        self,
        actor: AuthenticatedContext,
        *,
        code: str,
        name: str,
        sector: str = "",
        village: str = "",
        district: str = "",
        state: str = "",
        country: str = "India",
        owner_name: str = "",
        phone: str = "",
        notes: str = "",
    ) -> Enterprise:
        """Create a new enterprise record with immutable revision v1."""
        self._require_permission(actor, Permission.ENTERPRISE_CREATE)

        clean_code = code.strip().upper()
        clean_name = name.strip()
        if not clean_code:
            raise ValueError("Enterprise code must not be empty")
        if not clean_name:
            raise ValueError("Enterprise name must not be empty")
        if self._enterprise_repo.get_by_code(clean_code) is not None:
            raise ValueError(f"Enterprise code already exists: {clean_code}")

        now = utc_now_iso()
        enterprise = Enterprise(
            id=new_id(),
            code=clean_code,
            name=clean_name,
            sector=sector.strip(),
            village=village.strip(),
            district=district.strip(),
            state=state.strip(),
            country=country.strip() or "India",
            owner_name=owner_name.strip(),
            phone=phone.strip(),
            notes=notes.strip(),
            status=EnterpriseStatus.ACTIVE,
            version=1,
            created_at=now,
            updated_at=now,
            archived_at=None,
        )
        revision = EnterpriseRevision(
            id=new_id(),
            enterprise_id=enterprise.id,
            version=1,
            change_type=RevisionChangeType.CREATED,
            changed_by=f"user:{actor.user_id}",
            summary=f"Created enterprise '{enterprise.name}' ({enterprise.code})",
            snapshot=enterprise.to_snapshot(),
            created_at=now,
        )
        self._enterprise_repo.create(enterprise, revision)
        self._audit_logger.record(
            event_type="enterprise.created",
            actor=f"user:{actor.user_id}",
            entity_type="enterprise",
            entity_id=enterprise.id,
            summary=f"Created enterprise '{enterprise.name}' ({enterprise.code})",
            metadata={"version": 1, "code": enterprise.code},
        )
        logger.info("enterprise.created", enterprise_id=enterprise.id, code=enterprise.code)
        return enterprise

    def get_enterprise(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
    ) -> Enterprise:
        """Fetch an enterprise by ID."""
        self._require_permission(actor, Permission.ENTERPRISE_READ)
        enterprise = self._enterprise_repo.get_by_id(enterprise_id)
        if enterprise is None:
            raise EnterpriseNotFoundError(f"Enterprise not found: {enterprise_id}")
        return enterprise

    def list_enterprises(
        self,
        actor: AuthenticatedContext,
        *,
        search: str | None = None,
        status: EnterpriseStatus | None = None,
        sector: str | None = None,
        sort: str = "name",
        limit: int = 100,
        offset: int = 0,
    ) -> list[Enterprise]:
        """Search and filter enterprises with deterministic sorting and pagination."""
        self._require_permission(actor, Permission.ENTERPRISE_READ)
        return self._enterprise_repo.list_enterprises(
            search=search,
            status=status,
            sector=sector,
            sort=sort,
            limit=limit,
            offset=offset,
        )

    def list_enterprises_page(
        self,
        actor: AuthenticatedContext,
        *,
        search: str | None = None,
        status: EnterpriseStatus | None = None,
        sector: str | None = None,
        sort: str = "name",
        page: int = 1,
        page_size: int = 50,
    ) -> EnterprisePageResult:
        """Return one deterministically sorted SQL page plus exact filtered count."""
        self._require_permission(actor, Permission.ENTERPRISE_READ)
        bounded_size = max(1, min(int(page_size), 500))
        total_count = self._enterprise_repo.count_enterprises(
            search=search,
            status=status,
            sector=sector,
        )
        total_pages = 1 if total_count <= 0 else (total_count + bounded_size - 1) // bounded_size
        clamped_page = max(1, min(int(page), total_pages))
        offset = (clamped_page - 1) * bounded_size
        items = self._enterprise_repo.list_enterprises(
            search=search,
            status=status,
            sector=sector,
            sort=sort,
            limit=bounded_size,
            offset=offset,
        )
        return EnterprisePageResult(
            items=tuple(items),
            total_count=total_count,
            page=clamped_page,
            page_size=bounded_size,
        )

    def count_by_status(self, actor: AuthenticatedContext) -> dict[str, int]:
        """Return enterprise counts grouped by status value."""
        self._require_permission(actor, Permission.ENTERPRISE_READ)
        return self._enterprise_repo.count_by_status()

    def list_sectors(self, actor: AuthenticatedContext) -> list[str]:
        """Return distinct non-empty enterprise sectors sorted case-insensitively."""
        self._require_permission(actor, Permission.ENTERPRISE_READ)
        return self._enterprise_repo.list_sectors()

    def update_enterprise(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        expected_version: int | None = None,
        name: str | None = None,
        sector: str | None = None,
        village: str | None = None,
        district: str | None = None,
        state: str | None = None,
        country: str | None = None,
        owner_name: str | None = None,
        phone: str | None = None,
        notes: str | None = None,
        status: EnterpriseStatus | None = None,
        summary: str = "Updated enterprise details",
    ) -> Enterprise:
        """Update an enterprise with optimistic version check and immutable revision."""
        self._require_permission(actor, Permission.ENTERPRISE_UPDATE)
        existing = self._enterprise_repo.get_by_id(enterprise_id)
        if existing is None:
            raise EnterpriseNotFoundError(f"Enterprise not found: {enterprise_id}")

        if expected_version is not None and existing.version != expected_version:
            raise VersionConflictError(
                f"Enterprise {enterprise_id} version mismatch: "
                f"expected {expected_version}, found {existing.version}"
            )

        if name is not None and not name.strip():
            raise ValueError("Enterprise name must not be empty")

        now = utc_now_iso()
        new_version = existing.version + 1
        new_status = status if status is not None else existing.status
        archived_at = existing.archived_at
        if new_status == EnterpriseStatus.ARCHIVED and archived_at is None:
            archived_at = now
        elif new_status != EnterpriseStatus.ARCHIVED:
            archived_at = None

        updated = replace(
            existing,
            name=name.strip() if name is not None else existing.name,
            sector=sector.strip() if sector is not None else existing.sector,
            village=village.strip() if village is not None else existing.village,
            district=district.strip() if district is not None else existing.district,
            state=state.strip() if state is not None else existing.state,
            country=country.strip() if country is not None else existing.country,
            owner_name=owner_name.strip() if owner_name is not None else existing.owner_name,
            phone=phone.strip() if phone is not None else existing.phone,
            notes=notes.strip() if notes is not None else existing.notes,
            status=new_status,
            version=new_version,
            updated_at=now,
            archived_at=archived_at,
        )
        revision = EnterpriseRevision(
            id=new_id(),
            enterprise_id=updated.id,
            version=new_version,
            change_type=RevisionChangeType.UPDATED,
            changed_by=f"user:{actor.user_id}",
            summary=summary.strip() or "Updated enterprise details",
            snapshot=updated.to_snapshot(),
            created_at=now,
        )
        self._enterprise_repo.update(updated, revision)
        self._audit_logger.record(
            event_type="enterprise.updated",
            actor=f"user:{actor.user_id}",
            entity_type="enterprise",
            entity_id=updated.id,
            summary=revision.summary,
            metadata={"previous_version": existing.version, "new_version": new_version},
        )
        return updated

    def archive_enterprise(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        reason: str = "Archived by user",
    ) -> Enterprise:
        """Soft-archive an enterprise while keeping full history intact."""
        self._require_permission(actor, Permission.ENTERPRISE_ARCHIVE)
        existing = self._enterprise_repo.get_by_id(enterprise_id)
        if existing is None:
            raise EnterpriseNotFoundError(f"Enterprise not found: {enterprise_id}")
        if existing.status == EnterpriseStatus.ARCHIVED:
            return existing

        now = utc_now_iso()
        new_version = existing.version + 1
        archived = replace(
            existing,
            status=EnterpriseStatus.ARCHIVED,
            version=new_version,
            updated_at=now,
            archived_at=now,
        )
        revision = EnterpriseRevision(
            id=new_id(),
            enterprise_id=archived.id,
            version=new_version,
            change_type=RevisionChangeType.ARCHIVED,
            changed_by=f"user:{actor.user_id}",
            summary=reason.strip() or "Archived enterprise",
            snapshot=archived.to_snapshot(),
            created_at=now,
        )
        self._enterprise_repo.update(archived, revision)
        self._audit_logger.record(
            event_type="enterprise.archived",
            actor=f"user:{actor.user_id}",
            entity_type="enterprise",
            entity_id=archived.id,
            summary=revision.summary,
            metadata={"version": new_version},
        )
        return archived

    def restore_enterprise(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        reason: str = "Restored by user",
    ) -> Enterprise:
        """Restore a soft-archived enterprise to active status."""
        self._require_permission(actor, Permission.ENTERPRISE_ARCHIVE)
        existing = self._enterprise_repo.get_by_id(enterprise_id)
        if existing is None:
            raise EnterpriseNotFoundError(f"Enterprise not found: {enterprise_id}")
        if existing.status != EnterpriseStatus.ARCHIVED:
            return existing

        now = utc_now_iso()
        new_version = existing.version + 1
        restored = replace(
            existing,
            status=EnterpriseStatus.ACTIVE,
            version=new_version,
            updated_at=now,
            archived_at=None,
        )
        revision = EnterpriseRevision(
            id=new_id(),
            enterprise_id=restored.id,
            version=new_version,
            change_type=RevisionChangeType.RESTORED,
            changed_by=f"user:{actor.user_id}",
            summary=reason.strip() or "Restored enterprise",
            snapshot=restored.to_snapshot(),
            created_at=now,
        )
        self._enterprise_repo.update(restored, revision)
        self._audit_logger.record(
            event_type="enterprise.restored",
            actor=f"user:{actor.user_id}",
            entity_type="enterprise",
            entity_id=restored.id,
            summary=revision.summary,
            metadata={"version": new_version},
        )
        return restored

    def get_history(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        limit: int = 100,
    ) -> list[EnterpriseRevision]:
        """Return immutable version history for an enterprise newest-first."""
        self._require_permission(actor, Permission.ENTERPRISE_READ)
        if self._enterprise_repo.get_by_id(enterprise_id) is None:
            raise EnterpriseNotFoundError(f"Enterprise not found: {enterprise_id}")
        return self._enterprise_repo.list_revisions(enterprise_id, limit=limit)

    def assign_officer(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        user_id: str,
        role_label: str = "Field Officer",
    ) -> OfficerAssignment:
        """Assign a user to an enterprise (idempotent if already active)."""
        self._require_permission(actor, Permission.ENTERPRISE_ASSIGN)
        if self._enterprise_repo.get_by_id(enterprise_id) is None:
            raise EnterpriseNotFoundError(f"Enterprise not found: {enterprise_id}")

        existing = self._assignment_repo.get_active_assignment(enterprise_id, user_id)
        if existing is not None:
            return existing

        assignment = OfficerAssignment(
            id=new_id(),
            enterprise_id=enterprise_id,
            user_id=user_id,
            role_label=role_label.strip() or "Field Officer",
            assigned_by=f"user:{actor.user_id}",
            assigned_at=utc_now_iso(),
            unassigned_at=None,
        )
        self._assignment_repo.assign(assignment)
        self._audit_logger.record(
            event_type="enterprise.officer_assigned",
            actor=f"user:{actor.user_id}",
            entity_type="enterprise",
            entity_id=enterprise_id,
            summary=f"Assigned {user_id} as {assignment.role_label}",
            metadata={"assignment_id": assignment.id, "assignee_id": user_id},
        )
        return assignment

    def unassign_officer(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        assignment_id: str,
    ) -> bool:
        """Close an active officer assignment while preserving history."""
        self._require_permission(actor, Permission.ENTERPRISE_ASSIGN)
        closed = self._assignment_repo.unassign(assignment_id, utc_now_iso())
        if closed:
            self._audit_logger.record(
                event_type="enterprise.officer_unassigned",
                actor=f"user:{actor.user_id}",
                entity_type="enterprise",
                entity_id=enterprise_id,
                summary=f"Closed officer assignment {assignment_id}",
                metadata={"assignment_id": assignment_id},
            )
        return closed

    def list_assignments(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        include_inactive: bool = False,
    ) -> list[OfficerAssignment]:
        """List officer assignments for an enterprise."""
        self._require_permission(actor, Permission.ENTERPRISE_READ)
        return self._assignment_repo.list_assignments(
            enterprise_id,
            include_inactive=include_inactive,
        )

    def attach_document(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        filename: str,
        content: bytes,
        mime_type: str = "application/octet-stream",
    ) -> DocumentRecord:
        """Store document bytes safely and record checksum-verified metadata."""
        self._require_permission(actor, Permission.ENTERPRISE_UPDATE)
        if self._enterprise_repo.get_by_id(enterprise_id) is None:
            raise EnterpriseNotFoundError(f"Enterprise not found: {enterprise_id}")

        safe_name = _sanitize_filename(filename)
        doc_id = new_id()
        sha256 = hashlib.sha256(content).hexdigest()
        size_bytes = self._blob_store.save_blob(doc_id, content)

        is_encrypted = bool(getattr(self._blob_store, "encrypts_at_rest", False))
        record = DocumentRecord(
            id=doc_id,
            enterprise_id=enterprise_id,
            filename=safe_name,
            mime_type=mime_type.strip() or "application/octet-stream",
            size_bytes=size_bytes,
            sha256=sha256,
            storage_key=doc_id,
            encrypted=is_encrypted,
            uploaded_by=f"user:{actor.user_id}",
            created_at=utc_now_iso(),
            archived_at=None,
        )
        try:
            self._document_repo.add(record)
        except Exception:
            self._blob_store.delete_blob(doc_id)
            raise

        self._audit_logger.record(
            event_type="document.attached",
            actor=f"user:{actor.user_id}",
            entity_type="document",
            entity_id=doc_id,
            summary=f"Attached document '{safe_name}' to enterprise {enterprise_id}",
            metadata={
                "enterprise_id": enterprise_id,
                "size_bytes": size_bytes,
                "sha256": sha256,
                "encrypted": is_encrypted,
            },
        )
        return record

    def read_document(
        self,
        actor: AuthenticatedContext,
        document_id: str,
    ) -> tuple[DocumentRecord, bytes]:
        """Read document bytes after verifying SHA-256 integrity."""
        self._require_permission(actor, Permission.ENTERPRISE_READ)
        record = self._document_repo.get_by_id(document_id)
        if record is None:
            raise FileNotFoundError(f"Document not found: {document_id}")
        content = self._blob_store.read_blob(record.storage_key)
        actual_sha256 = hashlib.sha256(content).hexdigest()
        if not hmac.compare_digest(actual_sha256, record.sha256):
            raise DocumentIntegrityError(
                f"Document {document_id} failed SHA-256 integrity check"
            )
        return record, content

    def list_documents(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        include_archived: bool = False,
    ) -> list[DocumentRecord]:
        """List documents attached to an enterprise."""
        self._require_permission(actor, Permission.ENTERPRISE_READ)
        return self._document_repo.list_for_enterprise(
            enterprise_id,
            include_archived=include_archived,
        )

    def archive_document(
        self,
        actor: AuthenticatedContext,
        document_id: str,
    ) -> bool:
        """Soft-archive a document record without erasing audit history."""
        self._require_permission(actor, Permission.ENTERPRISE_ARCHIVE)
        record = self._document_repo.get_by_id(document_id)
        if record is None:
            return False
        archived = self._document_repo.archive(document_id, utc_now_iso())
        if archived:
            self._audit_logger.record(
                event_type="document.archived",
                actor=f"user:{actor.user_id}",
                entity_type="document",
                entity_id=document_id,
                summary=f"Archived document '{record.filename}'",
                metadata={"enterprise_id": record.enterprise_id},
            )
        return archived

    def _require_permission(
        self,
        actor: AuthenticatedContext,
        permission: Permission,
    ) -> None:
        if permission not in actor.permissions:
            self._audit_logger.record(
                event_type="auth.access_denied",
                actor=f"user:{actor.user_id}",
                entity_type="permission",
                entity_id=permission.value,
                summary=f"Denied permission '{permission.value}' to '{actor.username}'",
            )
            raise AuthorizationError(f"Missing required permission: {permission.value}")
