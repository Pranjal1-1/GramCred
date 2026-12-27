"""Portfolio analytics, snapshot-reproducible reports, and safe CSV/JSON exports."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import structlog

from gramcred.domain.entities.enterprise import EnterpriseStatus
from gramcred.domain.entities.financial import MonthlyFlowBucket, Transaction
from gramcred.domain.entities.identity import AuthorizationError, Permission
from gramcred.domain.entities.risk import RiskLevel
from gramcred.domain.value_objects import new_id, utc_now_iso
from gramcred.infrastructure.database.engine import transaction

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

    from gramcred.application.financial_service import FinancialService
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.domain.ports import AuditLogger
    from gramcred.domain.ports.enterprise import EnterpriseRepository
    from gramcred.domain.ports.risk import RiskAssessmentRepository

logger = structlog.get_logger("gramcred.analytics")


@dataclass(frozen=True)
class PortfolioSnapshot:
    """Exact portfolio-wide financial and risk summary."""

    total_enterprises: int
    active_enterprises: int
    archived_enterprises: int
    total_income_minor: int
    total_expense_minor: int
    net_cash_flow_minor: int
    total_outstanding_loan_minor: int
    risk_low_count: int
    risk_medium_count: int
    risk_high_count: int
    currency: str = "INR"

    def to_dict(self) -> dict[str, Any]:
        return {
            "currency": self.currency,
            "total_enterprises": self.total_enterprises,
            "active_enterprises": self.active_enterprises,
            "archived_enterprises": self.archived_enterprises,
            "total_income_minor": self.total_income_minor,
            "total_expense_minor": self.total_expense_minor,
            "net_cash_flow_minor": self.net_cash_flow_minor,
            "total_outstanding_loan_minor": self.total_outstanding_loan_minor,
            "risk_low_count": self.risk_low_count,
            "risk_medium_count": self.risk_medium_count,
            "risk_high_count": self.risk_high_count,
        }


@dataclass(frozen=True)
class EnterprisePerformanceRow:
    """Exact enterprise summary row for the Dashboard performance table."""

    enterprise_id: str
    enterprise_name: str
    income_minor: int
    expense_minor: int
    net_minor: int
    risk_label: str


@dataclass(frozen=True)
class DashboardSummary:
    """Bounded, DB-aggregated summary powering the Dashboard without UI reversal logic."""

    scoped_enterprise_count: int
    active_enterprise_count: int
    archived_enterprise_count: int
    total_income_minor: int
    total_expense_minor: int
    net_cash_flow_minor: int
    total_loan_disbursed_minor: int
    total_loan_repaid_minor: int
    outstanding_loan_minor: int
    income_tx_count: int
    expense_tx_count: int
    risk_low_count: int
    risk_medium_count: int
    risk_high_count: int
    monthly_flows: tuple[MonthlyFlowBucket, ...]
    performance_rows: tuple[EnterprisePerformanceRow, ...]
    recent_transactions: tuple[Transaction, ...]
    enterprise_names: dict[str, str]
    can_read_financials: bool
    currency: str = "INR"


@dataclass(frozen=True)
class ReportSnapshot:
    """Immutable persisted report reproducible via ``content_sha256``."""

    id: str
    report_type: str
    title: str
    content_sha256: str
    payload: dict[str, Any]
    created_by: str
    created_at: str


class AnalyticsService:
    """Computes portfolio analytics and produces reproducible, audited reports."""

    def __init__(
        self,
        *,
        conn: sqlite3.Connection,
        enterprise_repo: EnterpriseRepository,
        financial_service: FinancialService,
        risk_repo: RiskAssessmentRepository,
        audit_logger: AuditLogger,
    ) -> None:
        self._conn = conn
        self._enterprise_repo = enterprise_repo
        self._financial_service = financial_service
        self._risk_repo = risk_repo
        self._audit_logger = audit_logger

    def build_portfolio_snapshot(
        self,
        actor: AuthenticatedContext,
        *,
        currency: str = "INR",
    ) -> PortfolioSnapshot:
        """Aggregate exact financial and latest risk totals across all enterprises."""
        self._require_permission(actor, Permission.REPORT_READ)
        enterprises = self._enterprise_repo.list_enterprises(limit=500)

        active = sum(1 for e in enterprises if e.status == EnterpriseStatus.ACTIVE)
        archived = sum(1 for e in enterprises if e.status == EnterpriseStatus.ARCHIVED)

        total_inc = 0
        total_exp = 0
        total_loan = 0
        risk_low = 0
        risk_med = 0
        risk_high = 0

        for ent in enterprises:
            summary = self._financial_service.get_summary(actor, ent.id, currency=currency)
            total_inc += summary.total_income_minor
            total_exp += summary.total_expense_minor
            total_loan += summary.outstanding_loan_minor

            latest_risk = self._risk_repo.list_for_enterprise(ent.id, limit=1)
            if latest_risk:
                lvl = latest_risk[0].level
                if lvl == RiskLevel.LOW:
                    risk_low += 1
                elif lvl == RiskLevel.MEDIUM:
                    risk_med += 1
                else:
                    risk_high += 1

        return PortfolioSnapshot(
            total_enterprises=len(enterprises),
            active_enterprises=active,
            archived_enterprises=archived,
            total_income_minor=total_inc,
            total_expense_minor=total_exp,
            net_cash_flow_minor=total_inc - total_exp,
            total_outstanding_loan_minor=total_loan,
            risk_low_count=risk_low,
            risk_medium_count=risk_med,
            risk_high_count=risk_high,
            currency=currency,
        )

    def build_dashboard_summary(
        self,
        actor: AuthenticatedContext,
        *,
        enterprise_id: str | None = None,
        from_date: str | None = None,
        currency: str = "INR",
        max_months: int = 24,
        recent_limit: int = 8,
    ) -> DashboardSummary:
        """Compute bounded Dashboard KPIs, chart buckets, and recent entries in SQL."""
        all_ents = self._enterprise_repo.list_enterprises(limit=500)
        scoped_ents = (
            [e for e in all_ents if e.id == enterprise_id]
            if enterprise_id
            else all_ents
        )
        ent_names = {e.id: f"{e.code} — {e.name}" for e in all_ents}
        active_count = sum(1 for e in scoped_ents if e.status == EnterpriseStatus.ACTIVE)
        archived_count = sum(1 for e in scoped_ents if e.status == EnterpriseStatus.ARCHIVED)

        total_inc = 0
        total_exp = 0
        total_disb = 0
        total_repaid = 0
        inc_tx_count = 0
        exp_tx_count = 0
        risk_low = 0
        risk_med = 0
        risk_high = 0
        can_fin = True
        monthly_inc: dict[str, int] = defaultdict(int)
        monthly_exp: dict[str, int] = defaultdict(int)
        monthly_inc_cnt: dict[str, int] = defaultdict(int)
        monthly_exp_cnt: dict[str, int] = defaultdict(int)
        perf_rows: list[EnterprisePerformanceRow] = []

        for ent in scoped_ents:
            ent_inc = 0
            ent_exp = 0
            try:
                summary = self._financial_service.get_summary(
                    actor,
                    ent.id,
                    currency=currency,
                    from_date=from_date,
                )
                ent_inc = summary.total_income_minor
                ent_exp = summary.total_expense_minor
                total_disb += summary.total_loan_disbursed_minor
                total_repaid += summary.total_repayment_minor

                for bucket in self._financial_service.get_monthly_flows(
                    actor,
                    ent.id,
                    currency=currency,
                    from_date=from_date,
                    max_months=max_months,
                ):
                    monthly_inc[bucket.period] += bucket.income_minor
                    monthly_exp[bucket.period] += bucket.expense_minor
                    monthly_inc_cnt[bucket.period] += bucket.income_count
                    monthly_exp_cnt[bucket.period] += bucket.expense_count
                    inc_tx_count += bucket.income_count
                    exp_tx_count += bucket.expense_count
            except AuthorizationError:
                can_fin = False

            total_inc += ent_inc
            total_exp += ent_exp

            risk_label = "Unassessed"
            try:
                assessments = self._risk_repo.list_for_enterprise(ent.id, limit=1)
                if assessments:
                    lvl = assessments[0].level
                    if lvl == RiskLevel.LOW:
                        risk_low += 1
                    elif lvl == RiskLevel.MEDIUM:
                        risk_med += 1
                    else:
                        risk_high += 1
                    risk_label = f"{lvl.value.title()} ({assessments[0].score})"
            except AuthorizationError:
                risk_label = "Restricted"

            perf_rows.append(
                EnterprisePerformanceRow(
                    enterprise_id=ent.id,
                    enterprise_name=ent.name,
                    income_minor=ent_inc,
                    expense_minor=ent_exp,
                    net_minor=ent_inc - ent_exp,
                    risk_label=risk_label,
                )
            )

        perf_rows.sort(key=lambda r: r.net_minor, reverse=True)
        periods = sorted(set(monthly_inc.keys()) | set(monthly_exp.keys()))[-max_months:]
        buckets = tuple(
            MonthlyFlowBucket(
                period=ym,
                income_minor=monthly_inc[ym],
                expense_minor=monthly_exp[ym],
                income_count=monthly_inc_cnt[ym],
                expense_count=monthly_exp_cnt[ym],
            )
            for ym in periods
        )

        recent_txs: tuple[Transaction, ...] = ()
        if can_fin and scoped_ents:
            try:
                recent_txs = tuple(
                    self._financial_service.list_recent_effective(
                        actor,
                        [e.id for e in scoped_ents],
                        from_date=from_date,
                        limit=recent_limit,
                    )
                )
            except AuthorizationError:
                can_fin = False

        return DashboardSummary(
            scoped_enterprise_count=len(scoped_ents),
            active_enterprise_count=active_count,
            archived_enterprise_count=archived_count,
            total_income_minor=total_inc,
            total_expense_minor=total_exp,
            net_cash_flow_minor=total_inc - total_exp,
            total_loan_disbursed_minor=total_disb,
            total_loan_repaid_minor=total_repaid,
            outstanding_loan_minor=max(0, total_disb - total_repaid),
            income_tx_count=inc_tx_count,
            expense_tx_count=exp_tx_count,
            risk_low_count=risk_low,
            risk_medium_count=risk_med,
            risk_high_count=risk_high,
            monthly_flows=buckets,
            performance_rows=tuple(perf_rows),
            recent_transactions=recent_txs,
            enterprise_names=ent_names,
            can_read_financials=can_fin,
            currency=currency,
        )

    def create_portfolio_report(
        self,
        actor: AuthenticatedContext,
        *,
        title: str = "Portfolio Summary Report",
        currency: str = "INR",
    ) -> ReportSnapshot:
        """Persist an immutable SHA-256-fingerprinted portfolio report snapshot."""
        self._require_permission(actor, Permission.REPORT_READ)
        snapshot = self.build_portfolio_snapshot(actor, currency=currency)
        payload = snapshot.to_dict()
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        digest = hashlib.sha256(canonical).hexdigest()
        report = ReportSnapshot(
            id=new_id(),
            report_type="portfolio_summary",
            title=title.strip() or "Portfolio Summary Report",
            content_sha256=digest,
            payload=payload,
            created_by=f"user:{actor.user_id}",
            created_at=utc_now_iso(),
        )
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO reports (
                    id, report_type, title, content_sha256, payload_json, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report.id,
                    report.report_type,
                    report.title,
                    report.content_sha256,
                    canonical.decode("utf-8"),
                    report.created_by,
                    report.created_at,
                ),
            )
        self._audit_logger.record(
            event_type="report.created",
            actor=f"user:{actor.user_id}",
            entity_type="report",
            entity_id=report.id,
            summary=f"Created report '{report.title}'",
            metadata={"sha256": digest, "report_type": report.report_type},
        )
        return report

    def export_report_csv(
        self,
        actor: AuthenticatedContext,
        report: ReportSnapshot,
        export_dir: Path,
    ) -> Path:
        """Export a persisted report snapshot as CSV safely inside ``export_dir``."""
        self._require_permission(actor, Permission.REPORT_EXPORT)
        export_dir.mkdir(parents=True, exist_ok=True)
        root = export_dir.resolve()
        target = (root / f"report-{report.id}.csv").resolve()
        if not target.is_relative_to(root):
            raise ValueError("Export path escapes export directory")

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["metric", "value"])
        for key in sorted(report.payload.keys()):
            writer.writerow([key, report.payload[key]])

        fd, tmp_name = tempfile.mkstemp(dir=str(root), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(buf.getvalue())
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

        self._audit_logger.record(
            event_type="report.exported",
            actor=f"user:{actor.user_id}",
            entity_type="report",
            entity_id=report.id,
            summary=f"Exported report '{report.title}' to CSV",
            metadata={"format": "csv", "sha256": report.content_sha256},
        )
        return target

    def export_report_json(
        self,
        actor: AuthenticatedContext,
        report: ReportSnapshot,
        export_dir: Path,
    ) -> Path:
        """Export a persisted report snapshot as canonical JSON safely inside ``export_dir``."""
        self._require_permission(actor, Permission.REPORT_EXPORT)
        export_dir.mkdir(parents=True, exist_ok=True)
        root = export_dir.resolve()
        target = (root / f"report-{report.id}.json").resolve()
        if not target.is_relative_to(root):
            raise ValueError("Export path escapes export directory")

        content = json.dumps(
            {
                "id": report.id,
                "report_type": report.report_type,
                "title": report.title,
                "content_sha256": report.content_sha256,
                "created_at": report.created_at,
                "payload": report.payload,
            },
            indent=2,
            sort_keys=True,
        )
        fd, tmp_name = tempfile.mkstemp(dir=str(root), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

        self._audit_logger.record(
            event_type="report.exported",
            actor=f"user:{actor.user_id}",
            entity_type="report",
            entity_id=report.id,
            summary=f"Exported report '{report.title}' to JSON",
            metadata={"format": "json", "sha256": report.content_sha256},
        )
        return target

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
