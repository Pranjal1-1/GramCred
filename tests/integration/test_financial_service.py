"""Integration tests for FinancialService, immutable ledger, imports, loans, and QA."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.financial_service import FinancialService
from gramcred.domain.entities.financial import (
    AccountType,
    DuplicateTransactionError,
    LoanStatus,
    TransactionType,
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
from gramcred.infrastructure.database.financial_repositories import (
    SqliteFinancialAccountRepository,
    SqliteImportJobRepository,
    SqliteLoanRepository,
    SqliteTransactionRepository,
)
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.storage import LocalDocumentBlobStore


def _actor(user_id: str, username: str, role: Role) -> AuthenticatedContext:
    roles = frozenset({role})
    return AuthenticatedContext(
        session_id="s-1",
        user_id=user_id,
        username=username,
        display_name=username.title(),
        device_id="d-1",
        roles=roles,
        permissions=permissions_for_roles(roles),
    )


def _setup(
    conn: sqlite3.Connection,
    tmp_path: object,
) -> tuple[FinancialService, str, str, SqliteLoanRepository]:
    from pathlib import Path

    assert isinstance(tmp_path, Path)
    initialize_schema(conn)
    audit = SqliteAuditLogger(conn)
    ent_service = EnterpriseService(
        enterprise_repo=SqliteEnterpriseRepository(conn),
        assignment_repo=SqliteAssignmentRepository(conn),
        document_repo=SqliteDocumentRepository(conn),
        blob_store=LocalDocumentBlobStore(tmp_path / "docs"),
        audit_logger=audit,
    )
    owner = _actor("u-owner", "owner", Role.OWNER)
    ent = ent_service.create_enterprise(owner, code="FIN-1", name="Fin Farm")
    loan_repo = SqliteLoanRepository(conn)
    fin = FinancialService(
        account_repo=SqliteFinancialAccountRepository(conn),
        tx_repo=SqliteTransactionRepository(conn),
        loan_repo=loan_repo,
        import_repo=SqliteImportJobRepository(conn),
        audit_logger=audit,
    )
    account = fin.create_account(
        owner,
        enterprise_id=ent.id,
        name="Primary Cash",
        account_type=AccountType.CASH,
    )
    return fin, ent.id, account.id, loan_repo


@pytest.mark.integration
class TestFinancialIntegrity:
    """Tests enforcing ADR-004 immutability, exact math, imports, loans, and RBAC."""

    def test_immutable_ledger_reversals_corrections_and_summary(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: object,
    ) -> None:
        fin, ent_id, acct_id, _ = _setup(db_connection, tmp_path)
        manager = _actor("u-mgr", "manager", Role.MANAGER)
        officer = _actor("u-off", "officer", Role.FIELD_OFFICER)

        tx = fin.record_transaction(
            officer,
            enterprise_id=ent_id,
            account_id=acct_id,
            tx_type=TransactionType.INCOME,
            amount="1000.50",
            occurred_on="2026-12-01",
            category="milk_sales",
            idempotency_key="tx-idem-1",
        )
        assert tx.amount_minor == 100050

        # Duplicate idempotency key rejected.
        with pytest.raises(DuplicateTransactionError):
            fin.record_transaction(
                officer,
                enterprise_id=ent_id,
                account_id=acct_id,
                tx_type=TransactionType.INCOME,
                amount="1000.50",
                occurred_on="2026-12-01",
                idempotency_key="tx-idem-1",
            )

        # Direct UPDATE/DELETE blocked by SQLite append-only triggers.
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db_connection.execute("UPDATE transactions SET amount_minor = 1 WHERE id = ?", (tx.id,))
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db_connection.execute("DELETE FROM transactions WHERE id = ?", (tx.id,))

        # Field officer lacks FINANCIAL_CORRECT.
        with pytest.raises(AuthorizationError):
            fin.reverse_transaction(officer, tx.id)

        # Manager corrects amount via linked reversal + replacement.
        reversal, replacement = fin.correct_transaction(
            manager,
            tx.id,
            new_amount="1250.25",
            reason="Weighbridge recount",
        )
        assert reversal.reversal_of_id == tx.id
        assert reversal.amount_minor == -100050
        assert replacement.amount_minor == 125025

        # Double reversal rejected.
        with pytest.raises(DuplicateTransactionError):
            fin.reverse_transaction(manager, tx.id)

        # Add an expense and verify summary excludes the reversed original entry.
        fin.record_transaction(
            officer,
            enterprise_id=ent_id,
            account_id=acct_id,
            tx_type=TransactionType.EXPENSE,
            amount="250.25",
            occurred_on="2026-12-02",
            category="feed",
        )
        summary = fin.get_summary(manager, ent_id)
        assert summary.total_income_minor == 125025
        assert summary.total_expense_minor == 25025
        assert summary.net_cash_flow_minor == 100000
        assert summary.transaction_count == 2

    def test_loans_repayments_and_payoff(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: object,
    ) -> None:
        fin, ent_id, acct_id, loan_repo = _setup(db_connection, tmp_path)
        manager = _actor("u-mgr", "manager", Role.MANAGER)

        loan = fin.create_loan(
            manager,
            enterprise_id=ent_id,
            account_id=acct_id,
            lender_name="Gramin Bank",
            principal="5000.00",
            annual_interest_rate_bps=1200,
            disbursed_on="2026-11-01",
            due_on="2027-11-01",
        )
        fin.record_repayment(manager, loan.id, amount="2000.00", occurred_on="2026-12-01")
        summary = fin.get_summary(manager, ent_id)
        assert summary.outstanding_loan_minor == 300000
        stored = loan_repo.get_by_id(loan.id)
        assert stored is not None and stored.status == LoanStatus.ACTIVE

        fin.record_repayment(manager, loan.id, amount="3000.00", occurred_on="2026-12-15")
        summary2 = fin.get_summary(manager, ent_id)
        assert summary2.outstanding_loan_minor == 0
        stored2 = loan_repo.get_by_id(loan.id)
        assert stored2 is not None and stored2.status == LoanStatus.PAID_OFF

    def test_csv_import_preview_dedup_commit_and_quality_checks(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: object,
    ) -> None:
        fin, ent_id, acct_id, _ = _setup(db_connection, tmp_path)
        manager = _actor("u-mgr", "manager", Role.MANAGER)

        csv_data = "\n".join(
            [
                "date,type,amount,category,description,reference",
                "2026-12-01,income,500.00,sales,Morning batch,R1",
                "2026-12-01,income,500.00,sales,Morning batch,R1",  # duplicate in file
                "2026-12-02,expense,bad_amount,feed,Broken row,R2",  # invalid amount
                "2026-12-30,expense,120.00,,Unlabeled future item,R3",  # valid, triggers QA
            ]
        )

        preview = fin.preview_csv_import(
            manager,
            enterprise_id=ent_id,
            account_id=acct_id,
            source_name="ledger.csv",
            csv_text=csv_data,
        )
        assert preview.total_rows == 4
        assert preview.valid_count == 2
        assert preview.duplicate_count == 1
        assert preview.invalid_count == 1

        job = fin.commit_csv_import(
            manager,
            enterprise_id=ent_id,
            account_id=acct_id,
            source_name="ledger.csv",
            csv_text=csv_data,
        )
        assert job.imported_count == 2

        # Re-importing the exact same CSV treats previously imported rows as duplicates.
        second_preview = fin.preview_csv_import(
            manager,
            enterprise_id=ent_id,
            account_id=acct_id,
            source_name="ledger.csv",
            csv_text=csv_data,
        )
        assert second_preview.valid_count == 0
        assert second_preview.duplicate_count == 3

        issues = fin.run_data_quality_checks(manager, ent_id, today=date(2026, 12, 23))
        codes = {i.code for i in issues}
        assert "MISSING_CATEGORY" in codes
        assert "FUTURE_DATE" in codes
