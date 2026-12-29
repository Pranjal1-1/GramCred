"""SQLite adapters for enterprise CRUD, revisions, assignments, and documents."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from gramcred.domain.entities.enterprise import (
    DocumentRecord,
    Enterprise,
    EnterpriseRevision,
    EnterpriseStatus,
    OfficerAssignment,
    RevisionChangeType,
)
from gramcred.domain.ports.enterprise import (
    AssignmentRepository,
    DocumentRepository,
    EnterpriseRepository,
)
from gramcred.infrastructure.database.engine import connection_read, transaction
from gramcred.infrastructure.database.repositories import SqliteRepository

if TYPE_CHECKING:
    import sqlite3


def _build_enterprise_filter(
    *,
    search: str | None = None,
    status: EnterpriseStatus | None = None,
    sector: str | None = None,
) -> tuple[str, list[object]]:
    """Build parameterized WHERE clause for enterprise queries."""
    clauses: list[str] = []
    params: list[object] = []

    if status is not None:
        clauses.append("status = ?")
        params.append(status.value)
    if sector:
        clauses.append("sector = ? COLLATE NOCASE")
        params.append(sector.strip())
    if search:
        pattern = f"%{search.strip()}%"
        clauses.append(
            "(name LIKE ? OR code LIKE ? OR village LIKE ? OR district LIKE ? OR owner_name LIKE ?)"
        )
        params.extend([pattern, pattern, pattern, pattern, pattern])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where_sql, params


_ENTERPRISE_SORT_SQL: dict[str, str] = {
    "name": "name COLLATE NOCASE ASC, id ASC",
    "code": "code COLLATE NOCASE ASC, id ASC",
    "newest": "created_at DESC, id DESC",
    "status": "status ASC, name COLLATE NOCASE ASC, id ASC",
}


class SqliteEnterpriseRepository(SqliteRepository, EnterpriseRepository):
    """SQLite persistence for enterprises and append-only revision history."""

    def create(self, enterprise: Enterprise, revision: EnterpriseRevision) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO enterprises (
                    id, code, name, sector, village, district, state, country,
                    owner_name, phone, notes, status, version,
                    created_at, updated_at, archived_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    enterprise.id,
                    enterprise.code,
                    enterprise.name,
                    enterprise.sector,
                    enterprise.village,
                    enterprise.district,
                    enterprise.state,
                    enterprise.country,
                    enterprise.owner_name,
                    enterprise.phone,
                    enterprise.notes,
                    enterprise.status.value,
                    enterprise.version,
                    enterprise.created_at,
                    enterprise.updated_at,
                    enterprise.archived_at,
                ),
            )
            self._insert_revision(revision)

    def get_by_id(self, enterprise_id: str) -> Enterprise | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, code, name, sector, village, district, state, country,
                       owner_name, phone, notes, status, version,
                       created_at, updated_at, archived_at
                FROM enterprises
                WHERE id = ?
                """,
                (enterprise_id,),
            ).fetchone()
        return self._row_to_enterprise(row) if row is not None else None

    def get_by_code(self, code: str) -> Enterprise | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, code, name, sector, village, district, state, country,
                       owner_name, phone, notes, status, version,
                       created_at, updated_at, archived_at
                FROM enterprises
                WHERE code = ? COLLATE NOCASE
                """,
                (code,),
            ).fetchone()
        return self._row_to_enterprise(row) if row is not None else None

    def update(self, enterprise: Enterprise, revision: EnterpriseRevision) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                UPDATE enterprises
                SET code = ?, name = ?, sector = ?, village = ?, district = ?,
                    state = ?, country = ?, owner_name = ?, phone = ?, notes = ?,
                    status = ?, version = ?, updated_at = ?, archived_at = ?
                WHERE id = ?
                """,
                (
                    enterprise.code,
                    enterprise.name,
                    enterprise.sector,
                    enterprise.village,
                    enterprise.district,
                    enterprise.state,
                    enterprise.country,
                    enterprise.owner_name,
                    enterprise.phone,
                    enterprise.notes,
                    enterprise.status.value,
                    enterprise.version,
                    enterprise.updated_at,
                    enterprise.archived_at,
                    enterprise.id,
                ),
            )
            self._insert_revision(revision)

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
        bounded_limit = max(1, min(int(limit), 500))
        bounded_offset = max(0, int(offset))
        order_sql = _ENTERPRISE_SORT_SQL.get(sort, _ENTERPRISE_SORT_SQL["name"])
        where_sql, params = _build_enterprise_filter(
            search=search,
            status=status,
            sector=sector,
        )
        with connection_read(self._conn):
            rows = self._conn.execute(
                f"""
                SELECT id, code, name, sector, village, district, state, country,
                       owner_name, phone, notes, status, version,
                       created_at, updated_at, archived_at
                FROM enterprises
                {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                (*params, bounded_limit, bounded_offset),
            ).fetchall()
        return [self._row_to_enterprise(row) for row in rows]

    def count_enterprises(
        self,
        *,
        search: str | None = None,
        status: EnterpriseStatus | None = None,
        sector: str | None = None,
    ) -> int:
        where_sql, params = _build_enterprise_filter(
            search=search,
            status=status,
            sector=sector,
        )
        with connection_read(self._conn):
            row = self._conn.execute(
                f"SELECT COUNT(*) FROM enterprises {where_sql}",
                tuple(params),
            ).fetchone()
        return int(row[0]) if row is not None else 0

    def count_by_status(self) -> dict[str, int]:
        with connection_read(self._conn):
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM enterprises GROUP BY status"
            ).fetchall()
        return {str(row["status"]): int(row["cnt"]) for row in rows}

    def list_sectors(self) -> list[str]:
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT DISTINCT TRIM(sector) AS sector_name
                FROM enterprises
                WHERE TRIM(sector) != ''
                ORDER BY sector_name COLLATE NOCASE ASC
                """
            ).fetchall()
        return [str(row["sector_name"]) for row in rows]

    def list_revisions(
        self,
        enterprise_id: str,
        *,
        limit: int = 100,
    ) -> list[EnterpriseRevision]:
        bounded_limit = max(1, min(int(limit), 500))
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, enterprise_id, version, change_type, changed_by,
                       summary, snapshot_json, created_at
                FROM enterprise_revisions
                WHERE enterprise_id = ?
                ORDER BY version DESC
                LIMIT ?
                """,
                (enterprise_id, bounded_limit),
            ).fetchall()
        return [
            EnterpriseRevision(
                id=str(row["id"]),
                enterprise_id=str(row["enterprise_id"]),
                version=int(row["version"]),
                change_type=RevisionChangeType(str(row["change_type"])),
                changed_by=str(row["changed_by"]),
                summary=str(row["summary"]),
                snapshot=json.loads(str(row["snapshot_json"])),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]

    def _insert_revision(self, revision: EnterpriseRevision) -> None:
        snapshot_json = json.dumps(revision.snapshot, sort_keys=True, separators=(",", ":"))
        self._conn.execute(
            """
            INSERT INTO enterprise_revisions (
                id, enterprise_id, version, change_type, changed_by,
                summary, snapshot_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                revision.id,
                revision.enterprise_id,
                revision.version,
                revision.change_type.value,
                revision.changed_by,
                revision.summary,
                snapshot_json,
                revision.created_at,
            ),
        )

    @staticmethod
    def _row_to_enterprise(row: sqlite3.Row) -> Enterprise:
        return Enterprise(
            id=str(row["id"]),
            code=str(row["code"]),
            name=str(row["name"]),
            sector=str(row["sector"]),
            village=str(row["village"]),
            district=str(row["district"]),
            state=str(row["state"]),
            country=str(row["country"]),
            owner_name=str(row["owner_name"]),
            phone=str(row["phone"]),
            notes=str(row["notes"]),
            status=EnterpriseStatus(str(row["status"])),
            version=int(row["version"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            archived_at=str(row["archived_at"]) if row["archived_at"] is not None else None,
        )


class SqliteAssignmentRepository(SqliteRepository, AssignmentRepository):
    """SQLite persistence for officer-to-enterprise assignments."""

    def assign(self, assignment: OfficerAssignment) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO officer_assignments (
                    id, enterprise_id, user_id, role_label,
                    assigned_by, assigned_at, unassigned_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assignment.id,
                    assignment.enterprise_id,
                    assignment.user_id,
                    assignment.role_label,
                    assignment.assigned_by,
                    assignment.assigned_at,
                    assignment.unassigned_at,
                ),
            )

    def unassign(self, assignment_id: str, unassigned_at: str) -> bool:
        with transaction(self._conn):
            cursor = self._conn.execute(
                """
                UPDATE officer_assignments
                SET unassigned_at = ?
                WHERE id = ? AND unassigned_at IS NULL
                """,
                (unassigned_at, assignment_id),
            )
            return cursor.rowcount > 0

    def get_active_assignment(
        self,
        enterprise_id: str,
        user_id: str,
    ) -> OfficerAssignment | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, enterprise_id, user_id, role_label,
                       assigned_by, assigned_at, unassigned_at
                FROM officer_assignments
                WHERE enterprise_id = ? AND user_id = ? AND unassigned_at IS NULL
                """,
                (enterprise_id, user_id),
            ).fetchone()
        return self._row_to_assignment(row) if row is not None else None

    def list_assignments(
        self,
        enterprise_id: str,
        *,
        include_inactive: bool = False,
    ) -> list[OfficerAssignment]:
        with connection_read(self._conn):
            if include_inactive:
                rows = self._conn.execute(
                    """
                    SELECT id, enterprise_id, user_id, role_label,
                           assigned_by, assigned_at, unassigned_at
                    FROM officer_assignments
                    WHERE enterprise_id = ?
                    ORDER BY assigned_at DESC, id DESC
                    """,
                    (enterprise_id,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT id, enterprise_id, user_id, role_label,
                           assigned_by, assigned_at, unassigned_at
                    FROM officer_assignments
                    WHERE enterprise_id = ? AND unassigned_at IS NULL
                    ORDER BY assigned_at DESC, id DESC
                    """,
                    (enterprise_id,),
                ).fetchall()
        return [self._row_to_assignment(row) for row in rows]

    @staticmethod
    def _row_to_assignment(row: sqlite3.Row) -> OfficerAssignment:
        return OfficerAssignment(
            id=str(row["id"]),
            enterprise_id=str(row["enterprise_id"]),
            user_id=str(row["user_id"]),
            role_label=str(row["role_label"]),
            assigned_by=str(row["assigned_by"]),
            assigned_at=str(row["assigned_at"]),
            unassigned_at=str(row["unassigned_at"]) if row["unassigned_at"] is not None else None,
        )


class SqliteDocumentRepository(SqliteRepository, DocumentRepository):
    """SQLite persistence for enterprise document vault metadata."""

    def add(self, document: DocumentRecord) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO documents (
                    id, enterprise_id, filename, mime_type, size_bytes,
                    sha256, storage_key, encrypted, uploaded_by, created_at, archived_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document.id,
                    document.enterprise_id,
                    document.filename,
                    document.mime_type,
                    document.size_bytes,
                    document.sha256,
                    document.storage_key,
                    1 if document.encrypted else 0,
                    document.uploaded_by,
                    document.created_at,
                    document.archived_at,
                ),
            )

    def get_by_id(self, document_id: str) -> DocumentRecord | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, enterprise_id, filename, mime_type, size_bytes,
                       sha256, storage_key, encrypted, uploaded_by, created_at, archived_at
                FROM documents
                WHERE id = ?
                """,
                (document_id,),
            ).fetchone()
        return self._row_to_document(row) if row is not None else None

    def list_for_enterprise(
        self,
        enterprise_id: str,
        *,
        include_archived: bool = False,
    ) -> list[DocumentRecord]:
        with connection_read(self._conn):
            if include_archived:
                rows = self._conn.execute(
                    """
                    SELECT id, enterprise_id, filename, mime_type, size_bytes,
                           sha256, storage_key, encrypted, uploaded_by, created_at, archived_at
                    FROM documents
                    WHERE enterprise_id = ?
                    ORDER BY created_at DESC, id DESC
                    """,
                    (enterprise_id,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT id, enterprise_id, filename, mime_type, size_bytes,
                           sha256, storage_key, encrypted, uploaded_by, created_at, archived_at
                    FROM documents
                    WHERE enterprise_id = ? AND archived_at IS NULL
                    ORDER BY created_at DESC, id DESC
                    """,
                    (enterprise_id,),
                ).fetchall()
        return [self._row_to_document(row) for row in rows]

    def archive(self, document_id: str, archived_at: str) -> bool:
        with transaction(self._conn):
            cursor = self._conn.execute(
                """
                UPDATE documents
                SET archived_at = ?
                WHERE id = ? AND archived_at IS NULL
                """,
                (archived_at, document_id),
            )
            return cursor.rowcount > 0

    @staticmethod
    def _row_to_document(row: sqlite3.Row) -> DocumentRecord:
        return DocumentRecord(
            id=str(row["id"]),
            enterprise_id=str(row["enterprise_id"]),
            filename=str(row["filename"]),
            mime_type=str(row["mime_type"]),
            size_bytes=int(row["size_bytes"]),
            sha256=str(row["sha256"]),
            storage_key=str(row["storage_key"]),
            encrypted=bool(row["encrypted"]),
            uploaded_by=str(row["uploaded_by"]),
            created_at=str(row["created_at"]),
            archived_at=str(row["archived_at"]) if row["archived_at"] is not None else None,
        )
