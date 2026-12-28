"""Domain ports for financial accounts, immutable ledger, loans, and imports."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from gramcred.domain.ports import Repository

if TYPE_CHECKING:
    from gramcred.domain.entities.financial import (
        FinancialAccount,
        FinancialSummary,
        ImportJob,
        ImportRowResult,
        Loan,
        MonthlyFlowBucket,
        Transaction,
        TransactionType,
    )


class FinancialAccountRepository(Repository, ABC):
    """Persistence port for financial accounts."""

    @abstractmethod
    def create(self, account: FinancialAccount) -> None:
        ...

    @abstractmethod
    def get_by_id(self, account_id: str) -> FinancialAccount | None:
        ...

    @abstractmethod
    def list_for_enterprise(self, enterprise_id: str) -> list[FinancialAccount]:
        ...


class TransactionRepository(Repository, ABC):
    """Persistence port for immutable append-only ledger transactions."""

    @abstractmethod
    def append(self, tx: Transaction) -> None:
        ...

    @abstractmethod
    def get_by_id(self, tx_id: str) -> Transaction | None:
        ...

    @abstractmethod
    def get_by_idempotency_key(self, idempotency_key: str) -> Transaction | None:
        ...

    @abstractmethod
    def get_reversal_for(self, tx_id: str) -> Transaction | None:
        ...

    @abstractmethod
    def get_adjustment_links(
        self,
        enterprise_id: str,
        tx_ids: list[str],
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Return ``(reversed_by_map, replaced_by_map)`` for ``tx_ids`` in ``enterprise_id``."""
        ...

    @abstractmethod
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
        ...

    @abstractmethod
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
        ...

    @abstractmethod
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
        ...

    @abstractmethod
    def aggregate_summary(
        self,
        enterprise_id: str,
        *,
        account_id: str | None = None,
        currency: str = "INR",
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> FinancialSummary:
        ...

    @abstractmethod
    def aggregate_summaries_for_enterprises(
        self,
        enterprise_ids: list[str],
        *,
        currency: str = "INR",
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> dict[str, FinancialSummary]:
        ...

    @abstractmethod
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
        ...

    @abstractmethod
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
        ...

    @abstractmethod
    def list_recent_effective(
        self,
        enterprise_ids: list[str],
        *,
        from_date: str | None = None,
        to_date: str | None = None,
        limit: int = 8,
    ) -> list[Transaction]:
        ...


class LoanRepository(Repository, ABC):
    """Persistence port for enterprise loans."""

    @abstractmethod
    def create(self, loan: Loan) -> None:
        ...

    @abstractmethod
    def get_by_id(self, loan_id: str) -> Loan | None:
        ...

    @abstractmethod
    def list_for_enterprise(self, enterprise_id: str) -> list[Loan]:
        ...

    @abstractmethod
    def update_status(self, loan_id: str, status: str) -> None:
        ...


class ImportJobRepository(Repository, ABC):
    """Persistence port for import job history and row-level diagnostics."""

    @abstractmethod
    def save_job(self, job: ImportJob, rows: tuple[ImportRowResult, ...]) -> None:
        ...

    @abstractmethod
    def list_jobs(self, enterprise_id: str, *, limit: int = 50) -> list[ImportJob]:
        ...


__all__ = [
    "FinancialAccountRepository",
    "ImportJobRepository",
    "LoanRepository",
    "TransactionRepository",
]
