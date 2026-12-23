"""Integration tests for portfolio analytics, snapshot reports, and safe exports."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from gramcred.application.analytics_service import AnalyticsService
from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.financial_service import FinancialService
from gramcred.domain.entities.financial import AccountType, TransactionType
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
from gramcred.infrastructure.database.financial_repositories import (
    SqliteFinancialAccountRepository,
    SqliteImportJobRepository,
    SqliteLoanRepository,
    SqliteTransactionRepository,
)
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.database.risk_repositories import SqliteRiskAssessmentRepository
from gramcred.infrastructure.storage import LocalDocumentBlobStore

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path


def _actor(role: Role) -> AuthenticatedContext:
    roles = frozenset({role})
    return AuthenticatedContext(
        session_id="s-1",
        user_id=f"u-{role.value}",
        username=role.value,
        display_name=role.value,
        device_id="d-1",
        roles=roles,
        permissions=permissions_for_roles(roles),
    )


@pytest.mark.integration
class TestAnalyticsAndReporting:
    """Tests snapshot reproducibility, portfolio aggregation, exports, and RBAC."""

    def test_portfolio_report_reproducibility_and_exports(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        initialize_schema(db_connection)
        audit = SqliteAuditLogger(db_connection)
        manager = _actor(Role.MANAGER)
        auditor = _actor(Role.READ_ONLY_AUDITOR)

        ent_repo = SqliteEnterpriseRepository(db_connection)
        ent_svc = EnterpriseService(
            enterprise_repo=ent_repo,
            assignment_repo=SqliteAssignmentRepository(db_connection),
            document_repo=SqliteDocumentRepository(db_connection),
            blob_store=LocalDocumentBlobStore(tmp_path / "docs"),
            audit_logger=audit,
        )
        e1 = ent_svc.create_enterprise(manager, code="AN-1", name="Alpha")
        ent_svc.create_enterprise(manager, code="AN-2", name="Beta")

        fin = FinancialService(
            account_repo=SqliteFinancialAccountRepository(db_connection),
            tx_repo=SqliteTransactionRepository(db_connection),
            loan_repo=SqliteLoanRepository(db_connection),
            import_repo=SqliteImportJobRepository(db_connection),
            audit_logger=audit,
        )
        acct = fin.create_account(
            manager,
            enterprise_id=e1.id,
            name="Cash",
            account_type=AccountType.CASH,
        )
        fin.record_transaction(
            manager,
            enterprise_id=e1.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount="2000.00",
            occurred_on="2026-12-01",
            category="sales",
        )

        analytics = AnalyticsService(
            conn=db_connection,
            enterprise_repo=ent_repo,
            financial_service=fin,
            risk_repo=SqliteRiskAssessmentRepository(db_connection),
            audit_logger=audit,
        )
        r1 = analytics.create_portfolio_report(manager, title="Monthly Snapshot")
        r2 = analytics.create_portfolio_report(manager, title="Monthly Snapshot Repeat")
        assert r1.content_sha256 == r2.content_sha256
        assert r1.payload["total_enterprises"] == 2
        assert r1.payload["net_cash_flow_minor"] == 200000

        # Read-only auditor cannot export.
        with pytest.raises(AuthorizationError):
            analytics.export_report_csv(auditor, r1, tmp_path / "exports")

        csv_path = analytics.export_report_csv(manager, r1, tmp_path / "exports")
        json_path = analytics.export_report_json(manager, r1, tmp_path / "exports")
        assert csv_path.is_file()
        assert "net_cash_flow_minor,200000" in csv_path.read_text(encoding="utf-8")
        exported_json = json.loads(json_path.read_text(encoding="utf-8"))
        assert exported_json["content_sha256"] == r1.content_sha256
