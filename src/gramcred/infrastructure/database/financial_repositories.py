"""SQLite adapters for financial accounts, append-only transactions, loans, and imports."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from gramcred.domain.entities.financial import (
    AccountType,
    FinancialAccount,
    FinancialSummary,
    ImportJob,
    ImportRowResult,
    Loan,
    LoanStatus,
    MonthlyFlowBucket,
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
from gramcred.infrastructure.database.engine import connection_read, transaction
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
        with connection_read(self._conn):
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
        with connection_read(self._conn):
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
        with connection_read(self._conn):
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
        with connection_read(self._conn):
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
        with connection_read(self._conn):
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

    def get_adjustment_links(
        self,
        enterprise_id: str,
        tx_ids: list[str],
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Return ``(reversed_by_map, replaced_by_map)`` scoped to ``enterprise_id``."""
        unique_ids = list(dict.fromkeys(tx_ids))
        if not unique_ids:
            return {}, {}
        reversed_by: dict[str, str] = {}
        replaced_by: dict[str, str] = {}
        chunk_size = 400
        with connection_read(self._conn):
            for start in range(0, len(unique_ids), chunk_size):
                chunk = unique_ids[start : start + chunk_size]
                placeholders = ", ".join("?" for _ in chunk)
                rev_rows = self._conn.execute(
                    f"""
                    SELECT reversal_of_id, id
                    FROM transactions
                    WHERE enterprise_id = ?
                      AND reversal_of_id IN ({placeholders})
                    """,
                    (enterprise_id, *chunk),
                ).fetchall()
                for row in rev_rows:
                    reversed_by[str(row["reversal_of_id"])] = str(row["id"])

                repl_rows = self._conn.execute(
                    f"""
                    SELECT json_extract(metadata_json, '$.replaces_transaction_id') AS orig_id, id
                    FROM transactions
                    WHERE enterprise_id = ?
                      AND json_extract(metadata_json, '$.replaces_transaction_id') IN ({placeholders})
                    """,
                    (enterprise_id, *chunk),
                ).fetchall()
                for row in repl_rows:
                    if row["orig_id"] is not None:
                        replaced_by[str(row["orig_id"])] = str(row["id"])
        return reversed_by, replaced_by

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

        with connection_read(self._conn):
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
    def _build_tx_filter(
        enterprise_id: str,
        *,
        account_id: str | None = None,
        tx_type: TransactionType | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        search: str = "",
    ) -> tuple[str, list[object]]:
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
        clean_search = search.strip()
        if clean_search:
            pattern = f"%{clean_search}%"
            clauses.append("(category LIKE ? OR description LIKE ? OR reference LIKE ?)")
            params.extend([pattern, pattern, pattern])

        return " AND ".join(clauses), params

    def count_for_enterprise(
        self,
        enterprise_id: str,
        *,
        account_id: str | None = None,
        tx_type: TransactionType | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        search: str = "",
    ) -> int:
        where_sql, params = self._build_tx_filter(
            enterprise_id,
            account_id=account_id,
            tx_type=tx_type,
            from_date=from_date,
            to_date=to_date,
            search=search,
        )
        with connection_read(self._conn):
            row = self._conn.execute(
                f"SELECT COUNT(*) FROM transactions WHERE {where_sql}",
                tuple(params),
            ).fetchone()
        return int(row[0]) if row is not None else 0

    def list_page_for_enterprise(
        self,
        enterprise_id: str,
        *,
        account_id: str | None = None,
        tx_type: TransactionType | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        search: str = "",
        sort: str = "newest",
        limit: int = 250,
        offset: int = 0,
    ) -> list[Transaction]:
        where_sql, params = self._build_tx_filter(
            enterprise_id,
            account_id=account_id,
            tx_type=tx_type,
            from_date=from_date,
            to_date=to_date,
            search=search,
        )
        order_map = {
            "newest": "occurred_on DESC, created_at DESC, id DESC",
            "oldest": "occurred_on ASC, created_at ASC, id ASC",
            "amount_desc": "ABS(amount_minor) DESC, occurred_on DESC, id DESC",
            "amount_asc": "ABS(amount_minor) ASC, occurred_on DESC, id DESC",
        }
        order_sql = order_map.get(sort, order_map["newest"])
        bounded_limit = max(1, min(int(limit), 500))
        bounded_offset = max(0, int(offset))

        with connection_read(self._conn):
            rows = self._conn.execute(
                f"""
                SELECT id, enterprise_id, account_id, counterparty_account_id,
                       tx_type, amount_minor, currency, occurred_on, description,
                       category, reference, idempotency_key, reversal_of_id,
                       metadata_json, created_by, created_at
                FROM transactions
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                (*params, bounded_limit, bounded_offset),
            ).fetchall()
        return [self._row_to_tx(row) for row in rows]

    def aggregate_summary(
        self,
        enterprise_id: str,
        *,
        account_id: str | None = None,
        currency: str = "INR",
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> FinancialSummary:
        """Compute exact integer minor-unit totals in SQL excluding reversed entries."""
        clauses = [
            "enterprise_id = ?",
            "currency = ?",
            "tx_type != 'reversal'",
            "id NOT IN (SELECT reversal_of_id FROM transactions "
            "WHERE reversal_of_id IS NOT NULL AND enterprise_id = ?)",
        ]
        params: list[object] = [enterprise_id, currency, enterprise_id]
        if account_id is not None:
            clauses.append("account_id = ?")
            params.append(account_id)
        if from_date is not None:
            clauses.append("occurred_on >= ?")
            params.append(from_date)
        if to_date is not None:
            clauses.append("occurred_on <= ?")
            params.append(to_date)

        where_sql = " AND ".join(clauses)
        with connection_read(self._conn):
            row = self._conn.execute(
                f"""
                SELECT
                    COUNT(*) AS tx_count,
                    COALESCE(SUM(CASE WHEN tx_type = 'income' THEN amount_minor ELSE 0 END), 0) AS inc,
                    COALESCE(SUM(CASE WHEN tx_type = 'expense' THEN amount_minor ELSE 0 END), 0) AS exp,
                    COALESCE(SUM(CASE WHEN tx_type = 'receivable' THEN amount_minor ELSE 0 END), 0) AS recv,
                    COALESCE(SUM(CASE WHEN tx_type = 'payable' THEN amount_minor ELSE 0 END), 0) AS pay,
                    COALESCE(SUM(CASE WHEN tx_type = 'loan_disbursement' THEN amount_minor ELSE 0 END), 0) AS disb,
                    COALESCE(SUM(CASE WHEN tx_type = 'repayment' THEN amount_minor ELSE 0 END), 0) AS rep
                FROM transactions
                WHERE {where_sql}
                """,
                tuple(params),
            ).fetchone()

        tx_count = int(row["tx_count"]) if row is not None else 0
        income = int(row["inc"]) if row is not None else 0
        expense = int(row["exp"]) if row is not None else 0
        receivable = int(row["recv"]) if row is not None else 0
        payable = int(row["pay"]) if row is not None else 0
        disbursed = int(row["disb"]) if row is not None else 0
        repaid = int(row["rep"]) if row is not None else 0

        return FinancialSummary(
            enterprise_id=enterprise_id,
            currency=currency,
            total_income_minor=income,
            total_expense_minor=expense,
            net_cash_flow_minor=income - expense,
            total_receivable_minor=receivable,
            total_payable_minor=payable,
            total_loan_disbursed_minor=disbursed,
            total_repayment_minor=repaid,
            outstanding_loan_minor=max(0, disbursed - repaid),
            transaction_count=tx_count,
        )

    def aggregate_summaries_for_enterprises(
        self,
        enterprise_ids: list[str],
        *,
        currency: str = "INR",
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> dict[str, FinancialSummary]:
        """Compute exact integer minor-unit summaries across enterprises in batched SQL."""
        unique_ids = list(dict.fromkeys(enterprise_ids))
        if not unique_ids:
            return {}

        result: dict[str, FinancialSummary] = {
            eid: FinancialSummary(
                enterprise_id=eid,
                currency=currency,
                total_income_minor=0,
                total_expense_minor=0,
                net_cash_flow_minor=0,
                total_receivable_minor=0,
                total_payable_minor=0,
                total_loan_disbursed_minor=0,
                total_repayment_minor=0,
                outstanding_loan_minor=0,
                transaction_count=0,
            )
            for eid in unique_ids
        }
        chunk_size = 400
        with connection_read(self._conn):
            for start in range(0, len(unique_ids), chunk_size):
                chunk = unique_ids[start : start + chunk_size]
                placeholders = ", ".join("?" for _ in chunk)
                clauses = [
                    f"enterprise_id IN ({placeholders})",
                    "currency = ?",
                    "tx_type != 'reversal'",
                    f"id NOT IN (SELECT reversal_of_id FROM transactions "
                    f"WHERE reversal_of_id IS NOT NULL AND enterprise_id IN ({placeholders}))",
                ]
                params: list[object] = [*chunk, currency, *chunk]
                if from_date is not None:
                    clauses.append("occurred_on >= ?")
                    params.append(from_date)
                if to_date is not None:
                    clauses.append("occurred_on <= ?")
                    params.append(to_date)
                where_sql = " AND ".join(clauses)
                rows = self._conn.execute(
                    f"""
                    SELECT
                        enterprise_id,
                        COUNT(*) AS tx_count,
                        COALESCE(SUM(CASE WHEN tx_type = 'income' THEN amount_minor ELSE 0 END), 0) AS inc,
                        COALESCE(SUM(CASE WHEN tx_type = 'expense' THEN amount_minor ELSE 0 END), 0) AS exp,
                        COALESCE(SUM(CASE WHEN tx_type = 'receivable' THEN amount_minor ELSE 0 END), 0) AS recv,
                        COALESCE(SUM(CASE WHEN tx_type = 'payable' THEN amount_minor ELSE 0 END), 0) AS pay,
                        COALESCE(SUM(CASE WHEN tx_type = 'loan_disbursement' THEN amount_minor ELSE 0 END), 0) AS disb,
                        COALESCE(SUM(CASE WHEN tx_type = 'repayment' THEN amount_minor ELSE 0 END), 0) AS rep
                    FROM transactions
                    WHERE {where_sql}
                    GROUP BY enterprise_id
                    """,
                    tuple(params),
                ).fetchall()
                for row in rows:
                    eid = str(row["enterprise_id"])
                    income = int(row["inc"])
                    expense = int(row["exp"])
                    disbursed = int(row["disb"])
                    repaid = int(row["rep"])
                    result[eid] = FinancialSummary(
                        enterprise_id=eid,
                        currency=currency,
                        total_income_minor=income,
                        total_expense_minor=expense,
                        net_cash_flow_minor=income - expense,
                        total_receivable_minor=int(row["recv"]),
                        total_payable_minor=int(row["pay"]),
                        total_loan_disbursed_minor=disbursed,
                        total_repayment_minor=repaid,
                        outstanding_loan_minor=max(0, disbursed - repaid),
                        transaction_count=int(row["tx_count"]),
                    )
        return result

    def aggregate_monthly_flows(
        self,
        enterprise_id: str,
        *,
        account_id: str | None = None,
        currency: str = "INR",
        from_date: str | None = None,
        to_date: str | None = None,
        max_months: int = 24,
    ) -> list[MonthlyFlowBucket]:
        """Return bounded monthly integer minor-unit income/expense buckets."""
        return self.aggregate_monthly_flows_for_enterprises(
            [enterprise_id],
            account_id=account_id,
            currency=currency,
            from_date=from_date,
            to_date=to_date,
            max_months=max_months,
        )

    def aggregate_monthly_flows_for_enterprises(
        self,
        enterprise_ids: list[str],
        *,
        account_id: str | None = None,
        currency: str = "INR",
        from_date: str | None = None,
        to_date: str | None = None,
        max_months: int = 24,
    ) -> list[MonthlyFlowBucket]:
        """Return bounded monthly integer minor-unit income/expense buckets across enterprises."""
        unique_ids = list(dict.fromkeys(enterprise_ids))
        if not unique_ids:
            return []
        bounded_months = max(1, min(int(max_months), 120))
        totals: dict[str, list[int]] = {}
        chunk_size = 400
        with connection_read(self._conn):
            for start in range(0, len(unique_ids), chunk_size):
                chunk = unique_ids[start : start + chunk_size]
                placeholders = ", ".join("?" for _ in chunk)
                clauses = [
                    f"enterprise_id IN ({placeholders})",
                    "currency = ?",
                    "tx_type != 'reversal'",
                    f"id NOT IN (SELECT reversal_of_id FROM transactions "
                    f"WHERE reversal_of_id IS NOT NULL AND enterprise_id IN ({placeholders}))",
                ]
                params: list[object] = [*chunk, currency, *chunk]
                if account_id is not None:
                    clauses.append("account_id = ?")
                    params.append(account_id)
                if from_date is not None:
                    clauses.append("occurred_on >= ?")
                    params.append(from_date)
                if to_date is not None:
                    clauses.append("occurred_on <= ?")
                    params.append(to_date)
                where_sql = " AND ".join(clauses)
                rows = self._conn.execute(
                    f"""
                    SELECT
                        SUBSTR(occurred_on, 1, 7) AS ym,
                        COALESCE(SUM(CASE WHEN tx_type = 'income' THEN amount_minor ELSE 0 END), 0) AS inc,
                        COALESCE(SUM(CASE WHEN tx_type = 'expense' THEN amount_minor ELSE 0 END), 0) AS exp,
                        COALESCE(SUM(CASE WHEN tx_type = 'income' THEN 1 ELSE 0 END), 0) AS inc_cnt,
                        COALESCE(SUM(CASE WHEN tx_type = 'expense' THEN 1 ELSE 0 END), 0) AS exp_cnt
                    FROM transactions
                    WHERE {where_sql}
                    GROUP BY ym
                    """,
                    tuple(params),
                ).fetchall()
                for r in rows:
                    ym = str(r["ym"])
                    acc = totals.setdefault(ym, [0, 0, 0, 0])
                    acc[0] += int(r["inc"])
                    acc[1] += int(r["exp"])
                    acc[2] += int(r["inc_cnt"])
                    acc[3] += int(r["exp_cnt"])

        periods = sorted(totals.keys())[-bounded_months:]
        return [
            MonthlyFlowBucket(
                period=ym,
                income_minor=totals[ym][0],
                expense_minor=totals[ym][1],
                income_count=totals[ym][2],
                expense_count=totals[ym][3],
            )
            for ym in periods
        ]

    def list_recent_effective(
        self,
        enterprise_ids: list[str],
        *,
        from_date: str | None = None,
        to_date: str | None = None,
        limit: int = 8,
    ) -> list[Transaction]:
        """Return bounded recent effective transactions across ``enterprise_ids``."""
        if not enterprise_ids:
            return []
        bounded_limit = max(1, min(int(limit), 100))
        placeholders = ", ".join("?" for _ in enterprise_ids)
        clauses = [
            f"enterprise_id IN ({placeholders})",
            "tx_type != 'reversal'",
            f"id NOT IN (SELECT reversal_of_id FROM transactions "
            f"WHERE reversal_of_id IS NOT NULL AND enterprise_id IN ({placeholders}))",
        ]
        params: list[object] = [*enterprise_ids, *enterprise_ids]
        if from_date is not None:
            clauses.append("occurred_on >= ?")
            params.append(from_date)
        if to_date is not None:
            clauses.append("occurred_on <= ?")
            params.append(to_date)
        where_sql = " AND ".join(clauses)
        with connection_read(self._conn):
            rows = self._conn.execute(
                f"""
                SELECT id, enterprise_id, account_id, counterparty_account_id,
                       tx_type, amount_minor, currency, occurred_on, description,
                       category, reference, idempotency_key, reversal_of_id,
                       metadata_json, created_by, created_at
                FROM transactions
                WHERE {where_sql}
                ORDER BY occurred_on DESC, created_at DESC, id DESC
                LIMIT ?
                """,
                (*params, bounded_limit),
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
        with connection_read(self._conn):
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
        with connection_read(self._conn):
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
        with connection_read(self._conn):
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
