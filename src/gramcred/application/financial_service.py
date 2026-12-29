"""Application service for accounts, immutable ledger transactions, loans, imports, and QA.

All monetary calculations use exact integer minor units (never floats).
Posted transactions are immutable (enforced by SQLite triggers); changes happen
exclusively through linked reversal and replacement correction entries (ADR-004).
"""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import date
from typing import TYPE_CHECKING

import structlog

from gramcred.domain.entities.financial import (
    AccountNotFoundError,
    AccountType,
    DataQualityIssue,
    DuplicateTransactionError,
    FinancialAccount,
    FinancialSummary,
    ImportJob,
    ImportPreview,
    ImportRowResult,
    InvalidAmountError,
    Loan,
    LoanNotFoundError,
    LoanStatus,
    MonthlyFlowBucket,
    Transaction,
    TransactionNotFoundError,
    TransactionPage,
    TransactionType,
    parse_amount_minor,
)
from gramcred.domain.entities.identity import AuthorizationError, Permission
from gramcred.domain.value_objects import new_id, utc_now_iso

if TYPE_CHECKING:
    from decimal import Decimal

    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.domain.ports import AuditLogger
    from gramcred.domain.ports.financial import (
        FinancialAccountRepository,
        ImportJobRepository,
        LoanRepository,
        TransactionRepository,
    )

logger = structlog.get_logger("gramcred.financial")

_ALLOWED_IMPORT_TYPES: dict[str, TransactionType] = {
    "income": TransactionType.INCOME,
    "expense": TransactionType.EXPENSE,
    "transfer": TransactionType.TRANSFER,
    "receivable": TransactionType.RECEIVABLE,
    "payable": TransactionType.PAYABLE,
    "loan_disbursement": TransactionType.LOAN_DISBURSEMENT,
    "repayment": TransactionType.REPAYMENT,
    "asset_purchase": TransactionType.ASSET_PURCHASE,
    "liability_change": TransactionType.LIABILITY_CHANGE,
}


def _validate_iso_date(raw: str) -> str:
    cleaned = raw.strip()
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"Date must be ISO YYYY-MM-DD: {raw!r}") from exc
    return parsed.isoformat()


def _row_fingerprint(
    enterprise_id: str,
    account_id: str,
    occurred_on: str,
    tx_type: str,
    amount_minor: int,
    reference: str,
    description: str,
) -> str:
    raw = "|".join(
        [
            enterprise_id,
            account_id,
            occurred_on,
            tx_type,
            str(amount_minor),
            reference.strip().lower(),
            description.strip().lower(),
        ]
    )
    return "csv:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class FinancialService:
    """Coordinates financial accounts, ledger entries, loans, imports, and QA checks."""

    def __init__(
        self,
        *,
        account_repo: FinancialAccountRepository,
        tx_repo: TransactionRepository,
        loan_repo: LoanRepository,
        import_repo: ImportJobRepository,
        audit_logger: AuditLogger,
    ) -> None:
        self._account_repo = account_repo
        self._tx_repo = tx_repo
        self._loan_repo = loan_repo
        self._import_repo = import_repo
        self._audit_logger = audit_logger

    def create_account(
        self,
        actor: AuthenticatedContext,
        *,
        enterprise_id: str,
        name: str,
        account_type: AccountType,
        currency: str = "INR",
        opening_balance: Decimal | str = "0",
    ) -> FinancialAccount:
        """Create a new financial account for an enterprise."""
        self._require_permission(actor, Permission.FINANCIAL_WRITE)
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Account name must not be empty")
        opening_minor = parse_amount_minor(opening_balance, allow_negative=True)

        account = FinancialAccount(
            id=new_id(),
            enterprise_id=enterprise_id,
            name=clean_name,
            account_type=account_type,
            currency=currency.strip().upper() or "INR",
            opening_balance_minor=opening_minor,
            is_active=True,
            created_at=utc_now_iso(),
        )
        self._account_repo.create(account)
        self._audit_logger.record(
            event_type="financial.account_created",
            actor=f"user:{actor.user_id}",
            entity_type="financial_account",
            entity_id=account.id,
            summary=f"Created account '{account.name}' ({account.account_type.value})",
            metadata={"enterprise_id": enterprise_id, "currency": account.currency},
        )
        return account

    def list_accounts(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
    ) -> list[FinancialAccount]:
        """List financial accounts for an enterprise."""
        self._require_permission(actor, Permission.FINANCIAL_READ)
        return self._account_repo.list_for_enterprise(enterprise_id)

    def list_transactions(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        limit: int = 200,
    ) -> list[Transaction]:
        """List ledger transactions for an enterprise with RBAC enforcement."""
        self._require_permission(actor, Permission.FINANCIAL_READ)
        return self._tx_repo.list_for_enterprise(enterprise_id, limit=limit)

    def list_transactions_page(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        page: int = 1,
        page_size: int = 250,
        account_id: str | None = None,
        tx_type: TransactionType | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        search: str = "",
        sort: str = "newest",
    ) -> TransactionPage:
        """Return one deterministically sorted SQL-paginated slice of ledger entries."""
        self._require_permission(actor, Permission.FINANCIAL_READ)
        bounded_size = max(1, min(int(page_size), 500))
        total = self._tx_repo.count_for_enterprise(
            enterprise_id,
            account_id=account_id,
            tx_type=tx_type,
            from_date=from_date,
            to_date=to_date,
            search=search,
        )
        total_pages = 1 if total <= 0 else (total + bounded_size - 1) // bounded_size
        bounded_page = max(1, min(int(page), total_pages))
        offset = (bounded_page - 1) * bounded_size
        rows = self._tx_repo.list_page_for_enterprise(
            enterprise_id,
            account_id=account_id,
            tx_type=tx_type,
            from_date=from_date,
            to_date=to_date,
            search=search,
            sort=sort,
            limit=bounded_size,
            offset=offset,
        )
        is_filtered = bool(
            account_id is not None
            or tx_type is not None
            or from_date is not None
            or to_date is not None
            or search.strip()
        )
        return TransactionPage(
            enterprise_id=enterprise_id,
            items=tuple(rows),
            total_count=total,
            page=bounded_page,
            page_size=bounded_size,
            is_filtered=is_filtered,
            sort_key=sort,
        )

    def get_monthly_flows(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        account_id: str | None = None,
        currency: str = "INR",
        from_date: str | None = None,
        to_date: str | None = None,
        max_months: int = 24,
    ) -> list[MonthlyFlowBucket]:
        """Return bounded monthly integer minor-unit income/expense buckets."""
        self._require_permission(actor, Permission.FINANCIAL_READ)
        return self._tx_repo.aggregate_monthly_flows(
            enterprise_id,
            account_id=account_id,
            currency=currency,
            from_date=from_date,
            to_date=to_date,
            max_months=max_months,
        )

    def get_adjustment_links(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        tx_ids: list[str],
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Return ``(reversed_by_map, replaced_by_map)`` for ``tx_ids``."""
        self._require_permission(actor, Permission.FINANCIAL_READ)
        return self._tx_repo.get_adjustment_links(enterprise_id, tx_ids)

    def get_summaries_batch(
        self,
        actor: AuthenticatedContext,
        enterprise_ids: list[str],
        *,
        currency: str = "INR",
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> dict[str, FinancialSummary]:
        """Return exact SQL-aggregated summaries for multiple enterprises in batched queries."""
        self._require_permission(actor, Permission.FINANCIAL_READ)
        return self._tx_repo.aggregate_summaries_for_enterprises(
            enterprise_ids,
            currency=currency,
            from_date=from_date,
            to_date=to_date,
        )

    def get_monthly_flows_batch(
        self,
        actor: AuthenticatedContext,
        enterprise_ids: list[str],
        *,
        currency: str = "INR",
        from_date: str | None = None,
        to_date: str | None = None,
        max_months: int = 24,
    ) -> list[MonthlyFlowBucket]:
        """Return bounded monthly integer minor-unit buckets across multiple enterprises."""
        self._require_permission(actor, Permission.FINANCIAL_READ)
        return self._tx_repo.aggregate_monthly_flows_for_enterprises(
            enterprise_ids,
            currency=currency,
            from_date=from_date,
            to_date=to_date,
            max_months=max_months,
        )

    def list_recent_effective(
        self,
        actor: AuthenticatedContext,
        enterprise_ids: list[str],
        *,
        from_date: str | None = None,
        to_date: str | None = None,
        limit: int = 8,
    ) -> list[Transaction]:
        """Return bounded recent effective transactions across scoped enterprises."""
        self._require_permission(actor, Permission.FINANCIAL_READ)
        return self._tx_repo.list_recent_effective(
            enterprise_ids,
            from_date=from_date,
            to_date=to_date,
            limit=limit,
        )

    def record_transaction(
        self,
        actor: AuthenticatedContext,
        *,
        enterprise_id: str,
        account_id: str,
        tx_type: TransactionType,
        amount: Decimal | str,
        occurred_on: str,
        description: str = "",
        category: str = "",
        reference: str = "",
        idempotency_key: str = "",
        counterparty_account_id: str | None = None,
        metadata: dict[str, object] | None = None,
    ) -> Transaction:
        """Append a new immutable ledger transaction."""
        self._require_permission(actor, Permission.FINANCIAL_WRITE)
        if not isinstance(tx_type, TransactionType):
            tx_type = TransactionType(str(tx_type))
        if tx_type in {TransactionType.REVERSAL, TransactionType.CORRECTION}:
            raise ValueError("Use reverse_transaction() or correct_transaction() for adjustments")

        account = self._account_repo.get_by_id(account_id)
        if account is None or account.enterprise_id != enterprise_id:
            raise AccountNotFoundError(f"Account not found: {account_id}")

        clean_date = _validate_iso_date(occurred_on)
        amount_minor = parse_amount_minor(amount, allow_negative=False)

        clean_idem = idempotency_key.strip()
        if clean_idem and self._tx_repo.get_by_idempotency_key(clean_idem) is not None:
            raise DuplicateTransactionError(f"Duplicate idempotency key: {clean_idem}")

        tx = Transaction(
            id=new_id(),
            enterprise_id=enterprise_id,
            account_id=account_id,
            counterparty_account_id=counterparty_account_id,
            tx_type=tx_type,
            amount_minor=amount_minor,
            currency=account.currency,
            occurred_on=clean_date,
            description=description.strip(),
            category=category.strip(),
            reference=reference.strip(),
            idempotency_key=clean_idem,
            reversal_of_id=None,
            metadata=dict(metadata) if metadata is not None else {},
            created_by=f"user:{actor.user_id}",
            created_at=utc_now_iso(),
        )
        self._tx_repo.append(tx)
        self._audit_logger.record(
            event_type="financial.transaction_recorded",
            actor=f"user:{actor.user_id}",
            entity_type="transaction",
            entity_id=tx.id,
            summary=f"Recorded {tx.tx_type.value} of {tx.amount_minor} minor ({tx.currency})",
            metadata={"enterprise_id": enterprise_id, "occurred_on": clean_date},
        )
        return tx

    def reverse_transaction(
        self,
        actor: AuthenticatedContext,
        tx_id: str,
        *,
        reason: str = "Reversed by authorized user",
    ) -> Transaction:
        """Append a reversal entry linked to ``tx_id`` (never mutates/deletes original)."""
        self._require_permission(actor, Permission.FINANCIAL_CORRECT)
        original = self._tx_repo.get_by_id(tx_id)
        if original is None:
            raise TransactionNotFoundError(f"Transaction not found: {tx_id}")
        if original.tx_type == TransactionType.REVERSAL:
            raise ValueError("Cannot reverse a reversal entry")
        if self._tx_repo.get_reversal_for(tx_id) is not None:
            raise DuplicateTransactionError(f"Transaction {tx_id} has already been reversed")

        reversal = Transaction(
            id=new_id(),
            enterprise_id=original.enterprise_id,
            account_id=original.account_id,
            counterparty_account_id=original.counterparty_account_id,
            tx_type=TransactionType.REVERSAL,
            amount_minor=-original.amount_minor,
            currency=original.currency,
            occurred_on=original.occurred_on,
            description=reason.strip() or f"Reversal of {original.id}",
            category=original.category,
            reference=original.reference,
            idempotency_key=f"rev:{original.id}",
            reversal_of_id=original.id,
            metadata={"reversed_type": original.tx_type.value, "reason": reason.strip()},
            created_by=f"user:{actor.user_id}",
            created_at=utc_now_iso(),
        )
        self._tx_repo.append(reversal)
        self._audit_logger.record(
            event_type="financial.transaction_reversed",
            actor=f"user:{actor.user_id}",
            entity_type="transaction",
            entity_id=reversal.id,
            summary=f"Reversed transaction {original.id}",
            metadata={"original_tx_id": original.id, "reason": reason.strip()},
        )
        return reversal

    def correct_transaction(
        self,
        actor: AuthenticatedContext,
        tx_id: str,
        *,
        new_amount: Decimal | str | None = None,
        new_occurred_on: str | None = None,
        new_description: str | None = None,
        new_category: str | None = None,
        reason: str = "Corrected by authorized user",
    ) -> tuple[Transaction, Transaction]:
        """Reverse the original entry and append a corrected replacement entry."""
        self._require_permission(actor, Permission.FINANCIAL_CORRECT)
        original = self._tx_repo.get_by_id(tx_id)
        if original is None:
            raise TransactionNotFoundError(f"Transaction not found: {tx_id}")

        # Validate replacement fields BEFORE reversing so invalid input never leaves
        # a partially completed reversal behind.
        corrected_minor = (
            parse_amount_minor(new_amount, allow_negative=False)
            if new_amount is not None
            else original.amount_minor
        )
        corrected_date = (
            _validate_iso_date(new_occurred_on)
            if new_occurred_on is not None
            else original.occurred_on
        )
        reversal = self.reverse_transaction(actor, tx_id, reason=reason)
        replacement = Transaction(
            id=new_id(),
            enterprise_id=original.enterprise_id,
            account_id=original.account_id,
            counterparty_account_id=original.counterparty_account_id,
            tx_type=original.tx_type,
            amount_minor=corrected_minor,
            currency=original.currency,
            occurred_on=corrected_date,
            description=(
                new_description.strip() if new_description is not None else original.description
            ),
            category=new_category.strip() if new_category is not None else original.category,
            reference=original.reference,
            idempotency_key=f"corr:{original.id}:{reversal.id}",
            reversal_of_id=None,
            metadata={"replaces_transaction_id": original.id, "reason": reason.strip()},
            created_by=f"user:{actor.user_id}",
            created_at=utc_now_iso(),
        )
        self._tx_repo.append(replacement)
        self._audit_logger.record(
            event_type="financial.transaction_corrected",
            actor=f"user:{actor.user_id}",
            entity_type="transaction",
            entity_id=replacement.id,
            summary=f"Corrected transaction {original.id} -> {replacement.id}",
            metadata={
                "original_tx_id": original.id,
                "reversal_tx_id": reversal.id,
                "reason": reason.strip(),
            },
        )
        return reversal, replacement

    def create_loan(
        self,
        actor: AuthenticatedContext,
        *,
        enterprise_id: str,
        account_id: str,
        lender_name: str,
        principal: Decimal | str,
        annual_interest_rate_bps: int,
        disbursed_on: str,
        due_on: str,
    ) -> Loan:
        """Create a loan obligation and record the disbursement transaction."""
        self._require_permission(actor, Permission.FINANCIAL_WRITE)
        account = self._account_repo.get_by_id(account_id)
        if account is None or account.enterprise_id != enterprise_id:
            raise AccountNotFoundError(f"Account not found: {account_id}")
        if annual_interest_rate_bps < 0 or annual_interest_rate_bps > 10000:
            raise ValueError("Interest rate basis points must be between 0 and 10000")

        principal_minor = parse_amount_minor(principal, allow_negative=False)
        clean_disbursed = _validate_iso_date(disbursed_on)
        clean_due = _validate_iso_date(due_on)
        if clean_due < clean_disbursed:
            raise ValueError("Loan due date must not precede disbursement date")

        loan = Loan(
            id=new_id(),
            enterprise_id=enterprise_id,
            account_id=account_id,
            lender_name=lender_name.strip() or "Unnamed Lender",
            principal_minor=principal_minor,
            annual_interest_rate_bps=annual_interest_rate_bps,
            currency=account.currency,
            disbursed_on=clean_disbursed,
            due_on=clean_due,
            status=LoanStatus.ACTIVE,
            created_at=utc_now_iso(),
        )
        self._loan_repo.create(loan)
        self.record_transaction(
            actor,
            enterprise_id=enterprise_id,
            account_id=account_id,
            tx_type=TransactionType.LOAN_DISBURSEMENT,
            amount=principal,
            occurred_on=clean_disbursed,
            description=f"Loan disbursement from {loan.lender_name}",
            category="loan",
            reference=loan.id,
            metadata={"loan_id": loan.id},
        )
        return loan

    def record_repayment(
        self,
        actor: AuthenticatedContext,
        loan_id: str,
        *,
        amount: Decimal | str,
        occurred_on: str,
        reference: str = "",
    ) -> Transaction:
        """Record a loan repayment and update loan status when principal is repaid."""
        self._require_permission(actor, Permission.FINANCIAL_WRITE)
        loan = self._loan_repo.get_by_id(loan_id)
        if loan is None:
            raise LoanNotFoundError(f"Loan not found: {loan_id}")

        tx = self.record_transaction(
            actor,
            enterprise_id=loan.enterprise_id,
            account_id=loan.account_id,
            tx_type=TransactionType.REPAYMENT,
            amount=amount,
            occurred_on=occurred_on,
            description=f"Loan repayment to {loan.lender_name}",
            category="loan_repayment",
            reference=reference or loan.id,
            metadata={"loan_id": loan.id},
        )

        # Compute cumulative active repayments against this loan.
        txs = self._tx_repo.list_for_enterprise(loan.enterprise_id, limit=5000)
        reversed_ids = {t.reversal_of_id for t in txs if t.reversal_of_id is not None}
        repaid = sum(
            t.amount_minor
            for t in txs
            if t.tx_type == TransactionType.REPAYMENT
            and t.id not in reversed_ids
            and t.metadata.get("loan_id") == loan.id
        )
        if repaid >= loan.principal_minor:
            self._loan_repo.update_status(loan.id, LoanStatus.PAID_OFF.value)
        return tx

    def get_summary(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        account_id: str | None = None,
        currency: str = "INR",
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> FinancialSummary:
        """Compute exact SQL-aggregated summary excluding reversed original entries."""
        self._require_permission(actor, Permission.FINANCIAL_READ)
        return self._tx_repo.aggregate_summary(
            enterprise_id,
            account_id=account_id,
            currency=currency,
            from_date=from_date,
            to_date=to_date,
        )

    def preview_csv_import(
        self,
        actor: AuthenticatedContext,
        *,
        enterprise_id: str,
        account_id: str,
        source_name: str,
        csv_text: str,
    ) -> ImportPreview:
        """Validate CSV rows and detect duplicates before committing."""
        self._require_permission(actor, Permission.FINANCIAL_IMPORT)
        if self._account_repo.get_by_id(account_id) is None:
            raise AccountNotFoundError(f"Account not found: {account_id}")

        reader = csv.DictReader(io.StringIO(csv_text))
        seen_in_file: set[str] = set()
        results: list[ImportRowResult] = []
        valid_count = 0
        dup_count = 0
        invalid_count = 0

        for row_num, raw_row in enumerate(reader, start=2):
            occurred_on_raw = (raw_row.get("date") or raw_row.get("occurred_on") or "").strip()
            tx_type_raw = (raw_row.get("type") or raw_row.get("tx_type") or "").strip().lower()
            amount_raw = (raw_row.get("amount") or "").strip()
            category = (raw_row.get("category") or "").strip()
            description = (raw_row.get("description") or "").strip()
            reference = (raw_row.get("reference") or "").strip()

            try:
                occurred_on = _validate_iso_date(occurred_on_raw)
                if tx_type_raw not in _ALLOWED_IMPORT_TYPES:
                    raise ValueError(f"Unsupported transaction type: {tx_type_raw!r}")
                amount_minor = parse_amount_minor(amount_raw, allow_negative=False)
            except (ValueError, InvalidAmountError) as exc:
                invalid_count += 1
                results.append(
                    ImportRowResult(
                        row_number=row_num,
                        status="invalid",
                        occurred_on=occurred_on_raw,
                        tx_type=tx_type_raw,
                        category=category,
                        description=description,
                        reference=reference,
                        error=str(exc),
                    )
                )
                continue

            fingerprint = _row_fingerprint(
                enterprise_id,
                account_id,
                occurred_on,
                tx_type_raw,
                amount_minor,
                reference,
                description,
            )
            if (
                fingerprint in seen_in_file
                or self._tx_repo.get_by_idempotency_key(fingerprint) is not None
            ):
                dup_count += 1
                results.append(
                    ImportRowResult(
                        row_number=row_num,
                        status="duplicate",
                        occurred_on=occurred_on,
                        tx_type=tx_type_raw,
                        amount_minor=amount_minor,
                        category=category,
                        description=description,
                        reference=reference,
                        idempotency_key=fingerprint,
                        error="Duplicate transaction detected",
                    )
                )
                continue

            seen_in_file.add(fingerprint)
            valid_count += 1
            results.append(
                ImportRowResult(
                    row_number=row_num,
                    status="valid",
                    occurred_on=occurred_on,
                    tx_type=tx_type_raw,
                    amount_minor=amount_minor,
                    category=category,
                    description=description,
                    reference=reference,
                    idempotency_key=fingerprint,
                )
            )

        return ImportPreview(
            source_name=source_name,
            total_rows=len(results),
            valid_count=valid_count,
            duplicate_count=dup_count,
            invalid_count=invalid_count,
            rows=tuple(results),
        )

    def commit_csv_import(
        self,
        actor: AuthenticatedContext,
        *,
        enterprise_id: str,
        account_id: str,
        source_name: str,
        csv_text: str,
    ) -> ImportJob:
        """Preview, import valid non-duplicate rows, and persist import history."""
        self._require_permission(actor, Permission.FINANCIAL_IMPORT)
        preview = self.preview_csv_import(
            actor,
            enterprise_id=enterprise_id,
            account_id=account_id,
            source_name=source_name,
            csv_text=csv_text,
        )
        account = self._account_repo.get_by_id(account_id)
        if account is None:
            raise AccountNotFoundError(f"Account not found: {account_id}")

        imported_count = 0
        now = utc_now_iso()
        for row in preview.rows:
            if row.status != "valid":
                continue
            tx = Transaction(
                id=new_id(),
                enterprise_id=enterprise_id,
                account_id=account_id,
                tx_type=_ALLOWED_IMPORT_TYPES[row.tx_type],
                amount_minor=row.amount_minor,
                currency=account.currency,
                occurred_on=row.occurred_on,
                description=row.description,
                category=row.category,
                reference=row.reference,
                idempotency_key=row.idempotency_key,
                created_by=f"user:{actor.user_id}",
                created_at=now,
            )
            self._tx_repo.append(tx)
            imported_count += 1

        job = ImportJob(
            id=new_id(),
            enterprise_id=enterprise_id,
            source_name=source_name,
            total_rows=preview.total_rows,
            imported_count=imported_count,
            duplicate_count=preview.duplicate_count,
            invalid_count=preview.invalid_count,
            imported_by=f"user:{actor.user_id}",
            created_at=now,
        )
        self._import_repo.save_job(job, preview.rows)
        self._audit_logger.record(
            event_type="financial.import_committed",
            actor=f"user:{actor.user_id}",
            entity_type="import_job",
            entity_id=job.id,
            summary=f"Imported {imported_count}/{job.total_rows} rows from {source_name}",
            metadata={
                "enterprise_id": enterprise_id,
                "duplicates": job.duplicate_count,
                "invalid": job.invalid_count,
            },
        )
        return job

    def run_data_quality_checks(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        today: date | None = None,
    ) -> list[DataQualityIssue]:
        """Scan effective transactions for non-destructive quality warnings."""
        self._require_permission(actor, Permission.FINANCIAL_READ)
        ref_today = (today or date.today()).isoformat()
        txs = self._tx_repo.list_for_enterprise(enterprise_id, limit=5000)
        reversed_ids = {t.reversal_of_id for t in txs if t.reversal_of_id is not None}
        effective = [
            t for t in txs if t.tx_type != TransactionType.REVERSAL and t.id not in reversed_ids
        ]

        issues: list[DataQualityIssue] = []
        seen_signatures: dict[tuple[str, str, int, str], str] = {}

        for tx in effective:
            if not tx.category:
                issues.append(
                    DataQualityIssue(
                        code="MISSING_CATEGORY",
                        severity="info",
                        message=f"Transaction {tx.id} is missing a category",
                        transaction_id=tx.id,
                    )
                )
            if tx.occurred_on > ref_today:
                issues.append(
                    DataQualityIssue(
                        code="FUTURE_DATE",
                        severity="warning",
                        message=f"Transaction {tx.id} is dated in the future ({tx.occurred_on})",
                        transaction_id=tx.id,
                    )
                )
            sig = (tx.account_id, tx.occurred_on, tx.amount_minor, tx.tx_type.value)
            if sig in seen_signatures:
                issues.append(
                    DataQualityIssue(
                        code="POSSIBLE_DUPLICATE",
                        severity="warning",
                        message=(
                            f"Transaction {tx.id} matches date, type, and amount of "
                            f"{seen_signatures[sig]}"
                        ),
                        transaction_id=tx.id,
                    )
                )
            else:
                seen_signatures[sig] = tx.id

        return issues

    def _require_permission(
        self,
        actor: AuthenticatedContext,
        permission: Permission,
    ) -> None:
        if permission not in actor.permissions:
            self._audit_logger.record(
                event_type="auth.access_denied",
                actor=f"user:{actor.user_id}",
                entity_type="permission",
                entity_id=permission.value,
                summary=f"Denied permission '{permission.value}' to '{actor.username}'",
            )
            raise AuthorizationError(f"Missing required permission: {permission.value}")
