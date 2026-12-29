"""Financial domain entities and exact minor-unit monetary helpers.

No framework dependencies. All monetary amounts use integer minor units
(e.g., paise/cents, 100 per major unit) or ``Decimal`` — never binary floats.
Enforces immutable financial history per ADR-004 and docs/02_SRS.md (FR-004).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from typing import Any


class AccountType(StrEnum):
    """Supported financial account classifications."""

    CASH = "cash"
    BANK = "bank"
    MOBILE_MONEY = "mobile_money"
    RECEIVABLE = "receivable"
    PAYABLE = "payable"
    LOAN = "loan"
    ASSET = "asset"
    LIABILITY = "liability"
    INCOME = "income"
    EXPENSE = "expense"


class TransactionType(StrEnum):
    """Supported financial ledger transaction types (FR-004)."""

    INCOME = "income"
    EXPENSE = "expense"
    TRANSFER = "transfer"
    RECEIVABLE = "receivable"
    PAYABLE = "payable"
    LOAN_DISBURSEMENT = "loan_disbursement"
    REPAYMENT = "repayment"
    ASSET_PURCHASE = "asset_purchase"
    LIABILITY_CHANGE = "liability_change"
    REVERSAL = "reversal"
    CORRECTION = "correction"


class LoanStatus(StrEnum):
    """Lifecycle state for an enterprise loan."""

    ACTIVE = "active"
    PAID_OFF = "paid_off"
    DEFAULTED = "defaulted"


class FinancialError(Exception):
    """Base error for financial management workflows."""


class InvalidAmountError(FinancialError):
    """Raised when a monetary amount is malformed, non-finite, or out of range."""


class AccountNotFoundError(FinancialError):
    """Raised when a referenced financial account does not exist."""


class TransactionNotFoundError(FinancialError):
    """Raised when a referenced transaction does not exist."""


class DuplicateTransactionError(FinancialError):
    """Raised when a transaction violates idempotency or duplicate rules."""


class LoanNotFoundError(FinancialError):
    """Raised when a referenced loan does not exist."""


def decimal_to_minor(amount: Decimal, *, scale: int = 2) -> int:
    """Convert an exact ``Decimal`` amount to integer minor units."""
    if not isinstance(amount, Decimal) or not amount.is_finite():
        raise InvalidAmountError(f"Amount must be a finite Decimal: {amount!r}")
    factor = Decimal(10) ** scale
    scaled = amount * factor
    if scaled != scaled.to_integral_value():
        raise InvalidAmountError(f"Amount has more than {scale} decimal places: {amount}")
    return int(scaled.to_integral_value(rounding=ROUND_HALF_UP))


def minor_to_decimal(amount_minor: int, *, scale: int = 2) -> Decimal:
    """Convert integer minor units to an exact quantized ``Decimal``."""
    factor = Decimal(10) ** scale
    quantum = Decimal(1) / factor
    return (Decimal(int(amount_minor)) / factor).quantize(quantum)


def parse_amount_minor(raw: str | Decimal, *, scale: int = 2, allow_negative: bool = False) -> int:
    """Parse a string or Decimal into exact integer minor units."""
    if isinstance(raw, bool):
        raise InvalidAmountError("Boolean is not a valid monetary amount")
    if isinstance(raw, Decimal):
        value = raw
    else:
        cleaned = raw.strip().replace(",", "")
        if not cleaned:
            raise InvalidAmountError("Amount must not be empty")
        try:
            value = Decimal(cleaned)
        except InvalidOperation as exc:
            raise InvalidAmountError(f"Invalid numeric amount: {raw!r}") from exc

    minor = decimal_to_minor(value, scale=scale)
    if not allow_negative and minor <= 0:
        raise InvalidAmountError(f"Amount must be strictly positive: {value}")
    return minor


@dataclass(frozen=True)
class FinancialAccount:
    """Enterprise financial account."""

    id: str
    enterprise_id: str
    name: str
    account_type: AccountType
    created_at: str
    currency: str = "INR"
    opening_balance_minor: int = 0
    is_active: bool = True


@dataclass(frozen=True)
class Transaction:
    """Immutable append-only financial ledger entry."""

    id: str
    enterprise_id: str
    account_id: str
    tx_type: TransactionType
    amount_minor: int
    occurred_on: str  # YYYY-MM-DD
    created_by: str
    created_at: str
    currency: str = "INR"
    counterparty_account_id: str | None = None
    description: str = ""
    category: str = ""
    reference: str = ""
    idempotency_key: str = ""
    reversal_of_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Loan:
    """Enterprise loan obligation record."""

    id: str
    enterprise_id: str
    account_id: str
    lender_name: str
    principal_minor: int
    annual_interest_rate_bps: int  # basis points (e.g., 1200 = 12.00%)
    disbursed_on: str
    due_on: str
    created_at: str
    currency: str = "INR"
    status: LoanStatus = LoanStatus.ACTIVE


@dataclass(frozen=True)
class FinancialSummary:
    """Exact financial summary computed from immutable ledger entries."""

    enterprise_id: str
    currency: str
    total_income_minor: int
    total_expense_minor: int
    net_cash_flow_minor: int
    total_receivable_minor: int
    total_payable_minor: int
    total_loan_disbursed_minor: int
    total_repayment_minor: int
    outstanding_loan_minor: int
    transaction_count: int


@dataclass(frozen=True)
class TransactionPage:
    """Paginated immutable slice of ledger transactions with exact total count."""

    enterprise_id: str
    items: tuple[Transaction, ...]
    total_count: int
    page: int
    page_size: int
    is_filtered: bool = False
    sort_key: str = "newest"

    @property
    def total_pages(self) -> int:
        if self.total_count <= 0:
            return 1
        return (self.total_count + self.page_size - 1) // self.page_size

    @property
    def start_index(self) -> int:
        if not self.items:
            return 0
        return (self.page - 1) * self.page_size + 1

    @property
    def end_index(self) -> int:
        if not self.items:
            return 0
        return self.start_index + len(self.items) - 1


@dataclass(frozen=True)
class MonthlyFlowBucket:
    """Exact integer minor-unit monthly income/expense aggregate bucket."""

    period: str  # YYYY-MM
    income_minor: int
    expense_minor: int
    income_count: int = 0
    expense_count: int = 0


@dataclass(frozen=True)
class DataQualityIssue:
    """Non-destructive data-quality warning detected on financial records."""

    code: str
    severity: str  # "info" | "warning" | "error"
    message: str
    transaction_id: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ImportRowResult:
    """Validation result for a single row in a CSV/tabular import."""

    row_number: int
    status: str  # "valid" | "duplicate" | "invalid"
    occurred_on: str = ""
    tx_type: str = ""
    amount_minor: int = 0
    category: str = ""
    description: str = ""
    reference: str = ""
    idempotency_key: str = ""
    error: str = ""


@dataclass(frozen=True)
class ImportPreview:
    """Preview summary produced before committing an import job."""

    source_name: str
    total_rows: int
    valid_count: int
    duplicate_count: int
    invalid_count: int
    rows: tuple[ImportRowResult, ...]


@dataclass(frozen=True)
class ImportJob:
    """Persisted record of a completed data import."""

    id: str
    enterprise_id: str
    source_name: str
    total_rows: int
    imported_count: int
    duplicate_count: int
    invalid_count: int
    imported_by: str
    created_at: str


__all__ = [
    "AccountNotFoundError",
    "AccountType",
    "DataQualityIssue",
    "DuplicateTransactionError",
    "FinancialAccount",
    "FinancialError",
    "FinancialSummary",
    "ImportJob",
    "ImportPreview",
    "ImportRowResult",
    "InvalidAmountError",
    "Loan",
    "LoanNotFoundError",
    "LoanStatus",
    "Transaction",
    "TransactionNotFoundError",
    "TransactionType",
    "decimal_to_minor",
    "minor_to_decimal",
    "parse_amount_minor",
]
