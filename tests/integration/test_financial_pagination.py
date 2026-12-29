"""Integration tests for B4 SQL financial pagination, exact aggregation, and query plans."""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

import pytest

from gramcred.application.analytics_service import AnalyticsService
from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.financial_service import FinancialService
from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import ROLE_PERMISSIONS, AuthenticatedContext, Role
from gramcred.infrastructure.database.engine import batch_commit_hooks, initialize_schema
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
from gramcred.infrastructure.storage.document_store import LocalDocumentBlobStore

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path


def _owner_ctx() -> AuthenticatedContext:
    return AuthenticatedContext(
        user_id="usr-owner",
        username="owner",
        display_name="Owner",
        roles=frozenset({Role.OWNER}),
        permissions=ROLE_PERMISSIONS[Role.OWNER],
        session_id="sess-1",
        device_id="dev-1",
    )


def _wire_services(
    conn: sqlite3.Connection, tmp_path: Path
) -> tuple[EnterpriseService, FinancialService, AnalyticsService]:
    initialize_schema(conn)
    audit = SqliteAuditLogger(conn)
    ent_repo = SqliteEnterpriseRepository(conn)
    tx_repo = SqliteTransactionRepository(conn)
    fin = FinancialService(
        account_repo=SqliteFinancialAccountRepository(conn),
        tx_repo=tx_repo,
        loan_repo=SqliteLoanRepository(conn),
        import_repo=SqliteImportJobRepository(conn),
        audit_logger=audit,
    )
    ent = EnterpriseService(
        enterprise_repo=ent_repo,
        assignment_repo=SqliteAssignmentRepository(conn),
        document_repo=SqliteDocumentRepository(conn),
        blob_store=LocalDocumentBlobStore(tmp_path / "docs"),
        audit_logger=audit,
    )
    analytics = AnalyticsService(
        conn=conn,
        enterprise_repo=ent_repo,
        financial_service=fin,
        risk_repo=SqliteRiskAssessmentRepository(conn),
        audit_logger=audit,
    )
    return ent, fin, analytics


@pytest.mark.integration
class TestFinancialPaginationAndAggregates:
    """Verify exact SQL pagination, totals, reversals, isolation, and query plans."""

    def test_empty_result_and_page_bounds(
        self, db_connection: sqlite3.Connection, tmp_path: Path
    ) -> None:
        actor = _owner_ctx()
        ent_svc, fin_svc, _ = _wire_services(db_connection, tmp_path)
        ent = ent_svc.create_enterprise(actor, code="PG-01", name="Empty Dairy", sector="dairy")
        page = fin_svc.list_transactions_page(actor, ent.id, page=3, page_size=250)
        assert page.total_count == 0
        assert page.total_pages == 1
        assert page.page == 1
        assert page.items == ()
        assert page.start_index == 0
        assert page.end_index == 0
        assert page.is_filtered is False

    def test_pagination_filtering_sorting_reversals_and_isolation(
        self, db_connection: sqlite3.Connection, tmp_path: Path
    ) -> None:
        actor = _owner_ctx()
        ent_svc, fin_svc, analytics = _wire_services(db_connection, tmp_path)
        ent_a = ent_svc.create_enterprise(actor, code="PG-A", name="Dairy A", sector="dairy")
        ent_b = ent_svc.create_enterprise(actor, code="PG-B", name="Dairy B", sector="dairy")
        acc_a = fin_svc.create_account(actor, enterprise_id=ent_a.id, name="Cash A", account_type=AccountType.CASH)
        acc_b = fin_svc.create_account(actor, enterprise_id=ent_b.id, name="Cash B", account_type=AccountType.CASH)

        # Enterprise B entry must never leak into A.
        fin_svc.record_transaction(
            actor,
            enterprise_id=ent_b.id,
            account_id=acc_b.id,
            tx_type=TransactionType.INCOME,
            amount="9999.00",
            occurred_on="2026-12-01",
            category="other",
            description="Enterprise B revenue",
        )

        # Seed 620 transactions (> old 500 cap!) plus 1 reversed entry.
        base = date(2025, 1, 1)
        expected_income_minor = 0
        with batch_commit_hooks(db_connection):
            for i in range(620):
                d = (base + timedelta(days=i % 360)).isoformat()
                tx_type = TransactionType.INCOME if i % 2 == 0 else TransactionType.EXPENSE
                amt_str = f"{10 + (i % 50)}.25"
                tx = fin_svc.record_transaction(
                    actor,
                    enterprise_id=ent_a.id,
                    account_id=acc_a.id,
                    tx_type=tx_type,
                    amount=amt_str,
                    occurred_on=d,
                    category="milk_sales" if tx_type == TransactionType.INCOME else "feed",
                    description=f"Entry {i}",
                    reference=f"REF-{i:04d}",
                )
                if tx_type == TransactionType.INCOME:
                    expected_income_minor += tx.amount_minor

            # Add one income entry and reverse it — neither should count in totals.
            rev_target = fin_svc.record_transaction(
                actor,
                enterprise_id=ent_a.id,
                account_id=acc_a.id,
                tx_type=TransactionType.INCOME,
                amount="5000.00",
                occurred_on="2026-12-10",
                category="milk_sales",
                description="Mistaken entry",
                reference="REV-ME",
            )
            fin_svc.reverse_transaction(actor, rev_target.id, reason="Duplicate")

        # Total rows on ent_a = 620 + 1 original + 1 reversal = 622
        p1 = fin_svc.list_transactions_page(actor, ent_a.id, page=1, page_size=250)
        p2 = fin_svc.list_transactions_page(actor, ent_a.id, page=2, page_size=250)
        p3 = fin_svc.list_transactions_page(actor, ent_a.id, page=3, page_size=250)

        assert p1.total_count == 622
        assert p1.total_pages == 3
        assert (p1.start_index, p1.end_index) == (1, 250)
        assert (p2.start_index, p2.end_index) == (251, 500)
        assert (p3.start_index, p3.end_index) == (501, 622)
        assert len({t.id for t in p1.items + p2.items + p3.items}) == 622

        # Deterministic sorting check (re-running returns identical ID order)
        p1_again = fin_svc.list_transactions_page(actor, ent_a.id, page=1, page_size=250, sort="newest")
        assert [t.id for t in p1.items] == [t.id for t in p1_again.items]

        # Filtering + is_filtered flag
        filt = fin_svc.list_transactions_page(
            actor, ent_a.id, page=1, page_size=250, search="REF-001", tx_type=TransactionType.INCOME
        )
        assert filt.is_filtered is True
        assert filt.total_count >= 1
        assert all(t.tx_type == TransactionType.INCOME for t in filt.items)

        # Page size hard clamp <= 500
        clamped = fin_svc.list_transactions_page(actor, ent_a.id, page=1, page_size=9999)
        assert clamped.page_size == 500
        assert len(clamped.items) == 500

        # Exact integer minor-unit summary excludes reversed pair & ent_b
        summary = fin_svc.get_summary(actor, ent_a.id)
        assert summary.total_income_minor == expected_income_minor
        assert summary.transaction_count == 620

        # Dashboard summary uses DB-side aggregates & bounded recent rows
        ds = analytics.build_dashboard_summary(actor, enterprise_id=ent_a.id, recent_limit=8)
        assert ds.total_income_minor == expected_income_minor
        assert len(ds.recent_transactions) == 8
        assert len(ds.monthly_flows) <= 24

        # Verify EXPLAIN QUERY PLAN uses existing enterprise/date index
        plan_rows = db_connection.execute(
            """
            EXPLAIN QUERY PLAN
            SELECT id FROM transactions
            WHERE enterprise_id = ?
            ORDER BY occurred_on DESC, created_at DESC, id DESC
            LIMIT 250 OFFSET 0
            """,
            (ent_a.id,),
        ).fetchall()
        plan_text = " | ".join(str(r[3]) for r in plan_rows)
        assert "idx_transactions_ent_date" in plan_text
