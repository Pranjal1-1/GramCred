"""Application service for explainable deterministic + pluggable ML risk scoring.

Enforces FR-010, FR-011, FR-012, and ADR-007: every risk score includes explicit
evidence-backed factors and advisory-only recommendations.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from gramcred.domain.entities.identity import AuthorizationError, Permission
from gramcred.domain.entities.risk import (
    Recommendation,
    RiskAssessment,
    RiskFactor,
    RiskLevel,
    RiskThresholds,
)
from gramcred.domain.value_objects import new_id, utc_now_iso

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.domain.entities.pipeline import FeatureDataset
    from gramcred.domain.ports import AuditLogger
    from gramcred.domain.ports.pipeline import FeatureDatasetRepository
    from gramcred.domain.ports.risk import RiskAssessmentRepository, RiskClassifier

logger = structlog.get_logger("gramcred.risk")


class RiskService:
    """Evaluates enterprise risk with full factor provenance and RBAC."""

    def __init__(
        self,
        *,
        dataset_repo: FeatureDatasetRepository,
        risk_repo: RiskAssessmentRepository,
        audit_logger: AuditLogger,
        thresholds: RiskThresholds | None = None,
        classifier: RiskClassifier | None = None,
    ) -> None:
        self._dataset_repo = dataset_repo
        self._risk_repo = risk_repo
        self._audit_logger = audit_logger
        self._thresholds = thresholds or RiskThresholds()
        self._classifier = classifier

    @property
    def thresholds(self) -> RiskThresholds:
        """Return effective risk classification thresholds for UI legend transparency."""
        return self._thresholds

    def require_assess_permission(self, actor: AuthenticatedContext) -> None:
        """Enforce and audit ``Permission.RISK_READ`` (DbExecutor lane)."""
        self._require_permission(actor, Permission.RISK_READ)

    def compute_risk_assessment(
        self,
        actor: AuthenticatedContext,
        *,
        enterprise_id: str,
        dataset: FeatureDataset,
        outstanding_loan_minor: int = 0,
    ) -> RiskAssessment:
        """Evaluate deterministic risk rules and optional classifier purely in memory (zero SQLite)."""
        if Permission.RISK_READ not in actor.permissions:
            raise AuthorizationError(f"Missing required permission: {Permission.RISK_READ.value}")
        if dataset.enterprise_id != enterprise_id:
            raise ValueError(f"Feature dataset not found: {dataset.id}")

        factors: list[RiskFactor] = []
        recommendations: list[Recommendation] = []
        rows = dataset.rows
        total_income = sum(int(r.get("income_minor", 0)) for r in rows)
        total_expense = sum(int(r.get("expense_minor", 0)) for r in rows)
        net_total = total_income - total_expense

        # Rule 1: Negative cumulative cash flow
        if net_total < 0:
            factors.append(
                RiskFactor(
                    code="NEGATIVE_NET_CASH_FLOW",
                    label="Negative cumulative net cash flow",
                    points=35,
                    evidence=f"Net cash flow is {net_total} minor across {len(rows)} period(s)",
                    source="rule",
                )
            )
            recommendations.append(
                Recommendation(
                    reason="Expenses exceed recorded income over the analyzed window.",
                    evidence=f"Income={total_income}, Expense={total_expense} (minor units)",
                    confidence="high" if len(rows) >= 3 else "low",
                    time_window="next 30-90 days",
                )
            )

        # Rule 2: Consistency of positive cash-flow months
        if rows:
            positive_months = sum(1 for r in rows if int(r.get("net_cash_flow_minor", 0)) > 0)
            ratio = positive_months / len(rows)
            if ratio < self._thresholds.min_positive_months_ratio:
                factors.append(
                    RiskFactor(
                        code="VOLATILE_CASH_FLOW",
                        label="Low share of positive cash-flow months",
                        points=25,
                        evidence=f"{positive_months}/{len(rows)} positive months ({ratio:.0%})",
                        source="rule",
                    )
                )
                recommendations.append(
                    Recommendation(
                        reason="Cash flow is irregular across recent months.",
                        evidence=f"{positive_months} positive of {len(rows)} observed months",
                        confidence="medium" if len(rows) >= 3 else "low",
                        time_window="next 60-90 days",
                    )
                )

        # Rule 3: Debt-to-income ratio
        if outstanding_loan_minor > 0:
            dti = outstanding_loan_minor / total_income if total_income > 0 else 10.0
            if dti > self._thresholds.max_debt_to_income_ratio:
                factors.append(
                    RiskFactor(
                        code="HIGH_DEBT_TO_INCOME",
                        label="Elevated outstanding loan relative to income",
                        points=30,
                        evidence=(
                            f"Outstanding loan={outstanding_loan_minor} minor vs "
                            f"income={total_income} minor"
                        ),
                        source="rule",
                    )
                )
                recommendations.append(
                    Recommendation(
                        reason="Debt burden exceeds configured threshold relative to income.",
                        evidence=f"DTI ratio={dti:.2f} > {self._thresholds.max_debt_to_income_ratio:.2f}",
                        confidence="high" if total_income > 0 else "medium",
                        time_window="next 30-60 days",
                    )
                )

        # Rule 4: External/input data staleness notice
        if dataset.metadata.get("data_stale"):
            factors.append(
                RiskFactor(
                    code="STALE_EXTERNAL_DATA",
                    label="External data sources were stale during build",
                    points=10,
                    evidence="Feature dataset marked data_stale=True",
                    source="rule",
                )
            )

        rule_score = sum(f.points for f in factors)
        engine_name = "deterministic_rules"
        engine_version = "1.0.0"

        if self._classifier is not None:
            model_score, model_factors = self._classifier.score(dataset)
            factors.extend(model_factors)
            score = max(0, min(100, round(0.6 * rule_score + 0.4 * model_score)))
            engine_name = f"hybrid:{self._classifier.name}"
            engine_version = f"1.0.0+{self._classifier.version}"
        else:
            score = max(0, min(100, rule_score))

        if score >= self._thresholds.high_score_min:
            level = RiskLevel.HIGH
        elif score >= self._thresholds.medium_score_min:
            level = RiskLevel.MEDIUM
        else:
            level = RiskLevel.LOW

        return RiskAssessment(
            id=new_id(),
            enterprise_id=enterprise_id,
            dataset_id=dataset.id,
            score=score,
            level=level,
            engine_name=engine_name,
            engine_version=engine_version,
            factors=tuple(factors),
            recommendations=tuple(recommendations),
            created_by=f"user:{actor.user_id}",
            created_at=utc_now_iso(),
            metadata={"dataset_sha256": dataset.content_sha256},
        )

    def save_risk_assessment(
        self,
        actor: AuthenticatedContext,
        assessment: RiskAssessment,
    ) -> RiskAssessment:
        """Persist a computed ``RiskAssessment`` and record audit provenance (DbExecutor lane)."""
        self._require_permission(actor, Permission.RISK_READ)
        self._risk_repo.save(assessment)
        self._audit_logger.record(
            event_type="risk.assessed",
            actor=f"user:{actor.user_id}",
            entity_type="risk_assessment",
            entity_id=assessment.id,
            summary=f"Assessed risk as {assessment.level.value.upper()} ({assessment.score}/100)",
            metadata={
                "enterprise_id": assessment.enterprise_id,
                "dataset_id": assessment.dataset_id,
                "score": assessment.score,
                "level": assessment.level.value,
            },
        )
        logger.info(
            "risk.assessed",
            enterprise_id=assessment.enterprise_id,
            score=assessment.score,
            level=assessment.level.value,
        )
        return assessment

    def assess_risk(
        self,
        actor: AuthenticatedContext,
        *,
        enterprise_id: str,
        dataset_id: str,
        outstanding_loan_minor: int = 0,
    ) -> RiskAssessment:
        """Score an enterprise from a versioned feature dataset with explanations."""
        self._require_permission(actor, Permission.RISK_READ)
        dataset = self._dataset_repo.get_by_id(dataset_id)
        if dataset is None or dataset.enterprise_id != enterprise_id:
            raise ValueError(f"Feature dataset not found: {dataset_id}")

        assessment = self.compute_risk_assessment(
            actor,
            enterprise_id=enterprise_id,
            dataset=dataset,
            outstanding_loan_minor=outstanding_loan_minor,
        )
        return self.save_risk_assessment(actor, assessment)

    def list_assessments(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        limit: int = 50,
    ) -> list[RiskAssessment]:
        self._require_permission(actor, Permission.RISK_READ)
        return self._risk_repo.list_for_enterprise(enterprise_id, limit=limit)

    def get_latest_batch(
        self,
        actor: AuthenticatedContext,
        enterprise_ids: list[str],
    ) -> dict[str, RiskAssessment]:
        """Return latest risk assessment per enterprise ID with RBAC enforcement."""
        self._require_permission(actor, Permission.RISK_READ)
        return self._risk_repo.get_latest_for_enterprises(enterprise_ids)

    def count_latest_by_level(self, actor: AuthenticatedContext) -> dict[str, int]:
        """Count enterprises by their latest risk classification level."""
        self._require_permission(actor, Permission.RISK_READ)
        return self._risk_repo.count_latest_by_level()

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
