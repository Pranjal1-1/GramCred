"""UI integration tests for the Stage 5 Enterprises page."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from gramcred.application.enterprise_service import EnterpriseService
from gramcred.domain.entities.identity import (
    AuthenticatedContext,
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
from gramcred.presentation.pages.enterprises import EnterprisesPage

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

    from pytestqt.qtbot import QtBot


@pytest.mark.ui
class TestEnterprisesPage:
    """Verifies empty state, directory population, search, and filtering."""

    def test_empty_state_then_populated_table_and_search(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        initialize_schema(db_connection)
        service = EnterpriseService(
            enterprise_repo=SqliteEnterpriseRepository(db_connection),
            assignment_repo=SqliteAssignmentRepository(db_connection),
            document_repo=SqliteDocumentRepository(db_connection),
            blob_store=LocalDocumentBlobStore(tmp_path / "docs"),
            audit_logger=SqliteAuditLogger(db_connection),
        )
        actor = AuthenticatedContext(
            session_id="s-1",
            user_id="u-1",
            username="owner",
            display_name="Owner",
            device_id="d-1",
            roles=frozenset({Role.OWNER}),
            permissions=permissions_for_roles({Role.OWNER}),
        )

        page = EnterprisesPage(service=service, actor=actor)
        qtbot.addWidget(page)
        assert not page._empty_state.isHidden()
        assert page._table.rowCount() == 0

        service.create_enterprise(
            actor,
            code="ENT-101",
            name="Ganga Spices",
            sector="Food Processing",
            district="Mirzapur",
            state="UP",
        )
        service.create_enterprise(
            actor,
            code="ENT-102",
            name="Kashi Silk",
            sector="Textiles",
            district="Varanasi",
            state="UP",
        )
        page.refresh()

        assert page._empty_state.isHidden()
        assert page._table.rowCount() == 2

        page._search_edit.setText("spices")
        assert page._table.rowCount() == 1
        row_ent = page._table.model.row_at(0)
        assert row_ent is not None
        assert row_ent.code == "ENT-101"
