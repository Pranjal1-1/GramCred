"""SQLite adapters for financial accounts, append-only transactions, loans, and imports."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from gramcred.domain.entities.financial import (
    AccountType,
    FinancialAccount,
    ImportJob,
    ImportRowResult,
    Loan,
    LoanStatus,
    Transaction,
    TransactionType,
)
from gramcred.domain.ports.financial import (
    FinancialAccountRepository,
    ImportJobRepository,
    LoanRepository,
    TransactionRepository,
)
from gramcred.domain.value_objects import new_id
from gramcred.infrastructure.database.engine import transaction
from gramcred.infrastructure.database.repositories import SqliteRepository

if TYPE_CHECKING:
    import sqlite3


class SqliteFinancialAccountRepository(SqliteRepository, FinancialAccountRepository):
    """SQLite persistence for enterprise financial accounts."""

    def create(self, account: FinancialAccount) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO financial_accounts (
                    id, enterprise_id, name, account_type, currency,
                    opening_balance_minor, is_active, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    account.id,
                    account.enterprise_id,
                    account.name,
                    account.account_type.value,
                    account.currency,
                    account.opening_balance_minor,
                    1 if account.is_active else 0,
                    account.created_at,
                ),
            )

    def get_by_id(self, account_id: str) -> FinancialAccount | None:
        row = self._conn.execute(
            """
            SELECT id, enterprise_id, name, account_type, currency,
                   opening_balance_minor, is_active, created_at
            FROM financial_accounts
            WHERE id = ?
            """,
            (account_id,),
        ).fetchone()
        return self._row_to_account(row) if row is not None else None

    def list_for_enterprise(self, enterprise_id: str) -> list[FinancialAccount]:
        rows = self._conn.execute(
            """
            SELECT id, enterprise_id, name, account_type, currency,
                   opening_balance_minor, is_active, created_at
            FROM financial_accounts
            WHERE enterprise_id = ?
            ORDER BY name COLLATE NOCASE ASC
            """,
            (enterprise_id,),
        ).fetchall()
        return [self._row_to_account(row) for row in rows]

    @staticmethod
    def _row_to_account(row: sqlite3.Row) -> FinancialAccount:
        return FinancialAccount(
            id=str(row["id"]),
            enterprise_id=str(row["enterprise_id"]),
            name=str(row["name"]),
            account_type=AccountType(str(row["account_type"])),
            currency=str(row["currency"]),
            opening_balance_minor=int(row["opening_balance_minor"]),
            is_active=bool(row["is_active"]),
            created_at=str(row["created_at"]),
        )


class SqliteTransactionRepository(SqliteRepository, TransactionRepository):
    """Append-only SQLite persistence for financial ledger entries."""

    def append(self, tx: Transaction) -> None:
        metadata_json = json.dumps(tx.metadata, sort_keys=True, separators=(",", ":"))
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO transactions (
                    id, enterprise_id, account_id, counterparty_account_id,
                    tx_type, amount_minor, currency, occurred_on, description,
                    category, reference, idempotency_key, reversal_of_id,
                    metadata_json, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tx.id,
                    tx.enterprise_id,
                    tx.account_id,
                    tx.counterparty_account_id,
                    tx.tx_type.value,
                    tx.amount_minor,
                    tx.currency,
                    tx.occurred_on,
                    tx.description,
                    tx.category,
                    tx.reference,
                    tx.idempotency_key,
                    tx.reversal_of_id,
                    metadata_json,
                    tx.created_by,
                    tx.created_at,
                ),
            )

    def get_by_id(self, tx_id: str) -> Transaction | None:
        row = self._conn.execute(
            """
            SELECT id, enterprise_id, account_id, counterparty_account_id,
                   tx_type, amount_minor, currency, occurred_on, description,
                   category, reference, idempotency_key, reversal_of_id,
                   metadata_json, created_by, created_at
            FROM transactions
            WHERE id = ?
            """,
            (tx_id,),
        ).fetchone()
        return self._row_to_tx(row) if row is not None else None

    def get_by_idempotency_key(self, idempotency_key: str) -> Transaction | None:
        if not idempotency_key:
            return None
        row = self._conn.execute(
            """
            SELECT id, enterprise_id, account_id, counterparty_account_id,
                   tx_type, amount_minor, currency, occurred_on, description,
                   category, reference, idempotency_key, reversal_of_id,
                   metadata_json, created_by, created_at
            FROM transactions
            WHERE idempotency_key = ?
            """,
            (idempotency_key,),
        ).fetchone()
        return self._row_to_tx(row) if row is not None else None

    def get_reversal_for(self, tx_id: str) -> Transaction | None:
        row = self._conn.execute(
            """
            SELECT id, enterprise_id, account_id, counterparty_account_id,
                   tx_type, amount_minor, currency, occurred_on, description,
                   category, reference, idempotency_key, reversal_of_id,
                   metadata_json, created_by, created_at
            FROM transactions
            WHERE reversal_of_id = ?
            LIMIT 1
            """,
            (tx_id,),
        ).fetchone()
        return self._row_to_tx(row) if row is not None else None

    def list_for_enterprise(
        self,
        enterprise_id: str,
        *,
        account_id: str | None = None,
        tx_type: TransactionType | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> list[Transaction]:
        clauses = ["enterprise_id = ?"]
        params: list[object] = [enterprise_id]

        if account_id is not None:
            clauses.append("account_id = ?")
            params.append(account_id)
        if tx_type is not None:
            clauses.append("tx_type = ?")
            params.append(tx_type.value)
        if from_date is not None:
            clauses.append("occurred_on >= ?")
            params.append(from_date)
        if to_date is not None:
            clauses.append("occurred_on <= ?")
            params.append(to_date)

        bounded_limit = max(1, min(int(limit), 5000))
        bounded_offset = max(0, int(offset))
        where_sql = " AND ".join(clauses)

        rows = self._conn.execute(
            f"""
            SELECT id, enterprise_id, account_id, counterparty_account_id,
                   tx_type, amount_minor, currency, occurred_on, description,
                   category, reference, idempotency_key, reversal_of_id,
                   metadata_json, created_by, created_at
            FROM transactions
            WHERE {where_sql}
            ORDER BY occurred_on DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            (*params, bounded_limit, bounded_offset),
        ).fetchall()
        return [self._row_to_tx(row) for row in rows]

    @staticmethod
    def _row_to_tx(row: sqlite3.Row) -> Transaction:
        return Transaction(
            id=str(row["id"]),
            enterprise_id=str(row["enterprise_id"]),
            account_id=str(row["account_id"]),
            counterparty_account_id=(
                str(row["counterparty_account_id"])
                if row["counterparty_account_id"] is not None
                else None
            ),
            tx_type=TransactionType(str(row["tx_type"])),
            amount_minor=int(row["amount_minor"]),
            currency=str(row["currency"]),
            occurred_on=str(row["occurred_on"]),
            description=str(row["description"]),
            category=str(row["category"]),
            reference=str(row["reference"]),
            idempotency_key=str(row["idempotency_key"]),
            reversal_of_id=(
                str(row["reversal_of_id"]) if row["reversal_of_id"] is not None else None
            ),
            metadata=json.loads(str(row["metadata_json"])),
            created_by=str(row["created_by"]),
            created_at=str(row["created_at"]),
        )


class SqliteLoanRepository(SqliteRepository, LoanRepository):
    """SQLite persistence for enterprise loans."""

    def create(self, loan: Loan) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO loans (
                    id, enterprise_id, account_id, lender_name, principal_minor,
                    annual_interest_rate_bps, currency, disbursed_on, due_on,
                    status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    loan.id,
                    loan.enterprise_id,
                    loan.account_id,
                    loan.lender_name,
                    loan.principal_minor,
                    loan.annual_interest_rate_bps,
                    loan.currency,
                    loan.disbursed_on,
                    loan.due_on,
                    loan.status.value,
                    loan.created_at,
                ),
            )

    def get_by_id(self, loan_id: str) -> Loan | None:
        row = self._conn.execute(
            """
            SELECT id, enterprise_id, account_id, lender_name, principal_minor,
                   annual_interest_rate_bps, currency, disbursed_on, due_on,
                   status, created_at
            FROM loans
            WHERE id = ?
            """,
            (loan_id,),
        ).fetchone()
        return self._row_to_loan(row) if row is not None else None

    def list_for_enterprise(self, enterprise_id: str) -> list[Loan]:
        rows = self._conn.execute(
            """
            SELECT id, enterprise_id, account_id, lender_name, principal_minor,
                   annual_interest_rate_bps, currency, disbursed_on, due_on,
                   status, created_at
            FROM loans
            WHERE enterprise_id = ?
            ORDER BY disbursed_on DESC
            """,
            (enterprise_id,),
        ).fetchall()
        return [self._row_to_loan(row) for row in rows]

    def update_status(self, loan_id: str, status: str) -> None:
        with transaction(self._conn):
            self._conn.execute(
                "UPDATE loans SET status = ? WHERE id = ?",
                (status, loan_id),
            )

    @staticmethod
    def _row_to_loan(row: sqlite3.Row) -> Loan:
        return Loan(
            id=str(row["id"]),
            enterprise_id=str(row["enterprise_id"]),
            account_id=str(row["account_id"]),
            lender_name=str(row["lender_name"]),
            principal_minor=int(row["principal_minor"]),
            annual_interest_rate_bps=int(row["annual_interest_rate_bps"]),
            currency=str(row["currency"]),
            disbursed_on=str(row["disbursed_on"]),
            due_on=str(row["due_on"]),
            status=LoanStatus(str(row["status"])),
            created_at=str(row["created_at"]),
        )


class SqliteImportJobRepository(SqliteRepository, ImportJobRepository):
    """SQLite persistence for import history and row diagnostics."""

    def save_job(self, job: ImportJob, rows: tuple[ImportRowResult, ...]) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO import_jobs (
                    id, enterprise_id, source_name, total_rows,
                    imported_count, duplicate_count, invalid_count,
                    imported_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.id,
                    job.enterprise_id,
                    job.source_name,
                    job.total_rows,
                    job.imported_count,
                    job.duplicate_count,
                    job.invalid_count,
                    job.imported_by,
                    job.created_at,
                ),
            )
            for row in rows:
                self._conn.execute(
                    """
                    INSERT INTO import_rows (id, job_id, row_number, status, amount_minor, error)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (new_id(), job.id, row.row_number, row.status, row.amount_minor, row.error),
                )

    def list_jobs(self, enterprise_id: str, *, limit: int = 50) -> list[ImportJob]:
        bounded_limit = max(1, min(int(limit), 200))
        rows = self._conn.execute(
            """
            SELECT id, enterprise_id, source_name, total_rows,
                   imported_count, duplicate_count, invalid_count,
                   imported_by, created_at
            FROM import_jobs
            WHERE enterprise_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (enterprise_id, bounded_limit),
        ).fetchall()
        return [
            ImportJob(
                id=str(row["id"]),
                enterprise_id=str(row["enterprise_id"]),
                source_name=str(row["source_name"]),
                total_rows=int(row["total_rows"]),
                imported_count=int(row["imported_count"]),
                duplicate_count=int(row["duplicate_count"]),
                invalid_count=int(row["invalid_count"]),
                imported_by=str(row["imported_by"]),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]
