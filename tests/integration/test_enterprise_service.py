"""Integration tests for EnterpriseService, revisions, assignments, documents, and RBAC."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

import pytest

from gramcred.application.enterprise_service import EnterpriseService
from gramcred.domain.entities.enterprise import (
    DocumentIntegrityError,
    EnterpriseStatus,
    RevisionChangeType,
    VersionConflictError,
)
from gramcred.domain.entities.identity import (
    AuthenticatedContext,
    AuthorizationError,
    Role,
    permissions_for_roles,
)
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.database.enterprise_repositories import (
    SqliteAssignmentRepository,
    SqliteDocumentRepository,
    SqliteEnterpriseRepository,
)
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.storage import LocalDocumentBlobStore

if TYPE_CHECKING:
    from pathlib import Path


def _actor(user_id: str, username: str, role: Role) -> AuthenticatedContext:
    roles = frozenset({role})
    return AuthenticatedContext(
        session_id="sess-1",
        user_id=user_id,
        username=username,
        display_name=username.title(),
        device_id="dev-1",
        roles=roles,
        permissions=permissions_for_roles(roles),
    )


def _build_service(
    conn: sqlite3.Connection,
    tmp_path: Path,
) -> tuple[EnterpriseService, LocalDocumentBlobStore, SqliteAuditLogger]:
    initialize_schema(conn)
    blob_store = LocalDocumentBlobStore(tmp_path / "documents")
    audit = SqliteAuditLogger(conn)
    service = EnterpriseService(
        enterprise_repo=SqliteEnterpriseRepository(conn),
        assignment_repo=SqliteAssignmentRepository(conn),
        document_repo=SqliteDocumentRepository(conn),
        blob_store=blob_store,
        audit_logger=audit,
    )
    return service, blob_store, audit


@pytest.mark.integration
class TestEnterpriseService:
    """End-to-end enterprise management workflow tests."""

    def test_crud_versioning_history_and_archival(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        service, _, audit = _build_service(db_connection, tmp_path)
        manager = _actor("u-1", "manager", Role.MANAGER)

        created = service.create_enterprise(
            manager,
            code="ent-001",
            name="Asha Dairy Collective",
            sector="Dairy",
            village="Rampur",
            district="Varanasi",
            state="Uttar Pradesh",
            owner_name="Asha Devi",
        )
        assert created.code == "ENT-001"
        assert created.version == 1
        assert created.status == EnterpriseStatus.ACTIVE

        # Duplicate code rejected.
        with pytest.raises(ValueError, match="already exists"):
            service.create_enterprise(manager, code="ENT-001", name="Duplicate")

        # Update increments version and preserves immutable revision history.
        updated = service.update_enterprise(
            manager,
            created.id,
            expected_version=1,
            name="Asha Dairy Co-op",
            summary="Registered as cooperative",
        )
        assert updated.version == 2
        assert updated.name == "Asha Dairy Co-op"

        # Stale version conflict rejected.
        with pytest.raises(VersionConflictError):
            service.update_enterprise(manager, created.id, expected_version=1, name="Stale")

        # Soft archive and restore.
        archived = service.archive_enterprise(manager, created.id, reason="Seasonal pause")
        assert archived.status == EnterpriseStatus.ARCHIVED
        assert archived.archived_at is not None
        assert archived.version == 3

        restored = service.restore_enterprise(manager, created.id, reason="Resumed ops")
        assert restored.status == EnterpriseStatus.ACTIVE
        assert restored.archived_at is None
        assert restored.version == 4

        history = service.get_history(manager, created.id)
        assert [r.version for r in history] == [4, 3, 2, 1]
        assert [r.change_type for r in history] == [
            RevisionChangeType.RESTORED,
            RevisionChangeType.ARCHIVED,
            RevisionChangeType.UPDATED,
            RevisionChangeType.CREATED,
        ]
        # Snapshot v1 preserves the original name.
        assert history[-1].snapshot["name"] == "Asha Dairy Collective"

        # Revisions table is append-only at the SQLite trigger level.
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db_connection.execute(
                "DELETE FROM enterprise_revisions WHERE enterprise_id = ?",
                (created.id,),
            )

        assert len(audit.list_events(event_type="enterprise.created")) == 1
        assert len(audit.list_events(event_type="enterprise.archived")) == 1

    def test_search_filter_and_assignments(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        service, _, _ = _build_service(db_connection, tmp_path)
        manager = _actor("u-1", "manager", Role.MANAGER)

        e1 = service.create_enterprise(manager, code="E-1", name="Kisan Dairy", sector="Dairy")
        e2 = service.create_enterprise(manager, code="E-2", name="Maya Looms", sector="Handloom")
        service.archive_enterprise(manager, e2.id)

        assert [e.id for e in service.list_enterprises(manager, search="kisan")] == [e1.id]
        assert [e.id for e in service.list_enterprises(manager, status=EnterpriseStatus.ARCHIVED)] == [e2.id]

        # Idempotent assignment + soft unassign preserves history.
        a1 = service.assign_officer(manager, e1.id, user_id="officer-7", role_label="Lead Officer")
        a2 = service.assign_officer(manager, e1.id, user_id="officer-7", role_label="Lead Officer")
        assert a1.id == a2.id
        assert len(service.list_assignments(manager, e1.id)) == 1

        assert service.unassign_officer(manager, e1.id, a1.id) is True
        assert service.list_assignments(manager, e1.id) == []
        inactive = service.list_assignments(manager, e1.id, include_inactive=True)
        assert len(inactive) == 1
        assert inactive[0].is_active is False

    def test_document_vault_integrity_and_rbac(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        service, blob_store, _ = _build_service(db_connection, tmp_path)
        manager = _actor("u-1", "manager", Role.MANAGER)
        auditor = _actor("u-2", "auditor", Role.READ_ONLY_AUDITOR)

        ent = service.create_enterprise(manager, code="E-DOC", name="Doc Enterprise")

        # Auditor cannot create, update, archive, or attach documents.
        with pytest.raises(AuthorizationError):
            service.create_enterprise(auditor, code="X", name="Blocked")
        with pytest.raises(AuthorizationError):
            service.attach_document(auditor, ent.id, filename="a.txt", content=b"nope")

        # Filename directory traversal is stripped cleanly.
        doc = service.attach_document(
            manager,
            ent.id,
            filename=r"..\..\secrets\receipt.pdf",
            content=b"%PDF-1.4 sample receipt",
            mime_type="application/pdf",
        )
        assert doc.filename == "receipt.pdf"
        assert doc.encrypted is False

        # Auditor can read and verify documents.
        fetched_meta, fetched_bytes = service.read_document(auditor, doc.id)
        assert fetched_meta.id == doc.id
        assert fetched_bytes == b"%PDF-1.4 sample receipt"

        # Tampering with the underlying blob fails SHA-256 verification.
        blob_path = tmp_path / "documents" / f"{doc.storage_key}.bin"
        blob_path.write_bytes(b"corrupted bytes")
        with pytest.raises(DocumentIntegrityError):
            service.read_document(auditor, doc.id)

        # Direct blob store rejects traversal keys.
        with pytest.raises(ValueError, match="Invalid storage key"):
            blob_store.save_blob("../escape", b"bad")

        assert service.archive_document(manager, doc.id) is True
        assert service.list_documents(auditor, ent.id) == []
        assert len(service.list_documents(auditor, ent.id, include_archived=True)) == 1
