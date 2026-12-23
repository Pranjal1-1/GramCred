"""Integration tests for deterministic + pluggable ML risk scoring and explanations."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.risk_service import RiskService
from gramcred.domain.entities.identity import (
    AuthenticatedContext,
    Role,
    permissions_for_roles,
)
from gramcred.domain.entities.pipeline import FeatureDataset
from gramcred.domain.entities.risk import RiskFactor, RiskLevel
from gramcred.domain.ports.risk import RiskClassifier
from gramcred.domain.value_objects import new_id, utc_now_iso
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.database.enterprise_repositories import (
    SqliteAssignmentRepository,
    SqliteDocumentRepository,
    SqliteEnterpriseRepository,
)
from gramcred.infrastructure.database.pipeline_repositories import SqliteFeatureDatasetRepository
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.database.risk_repositories import SqliteRiskAssessmentRepository
from gramcred.infrastructure.storage import LocalDocumentBlobStore

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path


class _StubClassifier(RiskClassifier):
    @property
    def name(self) -> str:
        return "stub_rf"

    @property
    def version(self) -> str:
        return "0.1"

    def score(self, dataset: FeatureDataset) -> tuple[int, list[RiskFactor]]:
        return (
            80,
            [
                RiskFactor(
                    code="MODEL_HIGH_VARIANCE",
                    label="Elevated model variance signal",
                    points=20,
                    evidence="Stub classifier score=80",
                    source="model",
                )
            ],
        )


@pytest.mark.integration
class TestRiskService:
    """Verifies traceable risk factors, thresholds, advisory recommendations, and persistence."""

    def test_high_risk_assessment_and_hybrid_classifier(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        initialize_schema(db_connection)
        audit = SqliteAuditLogger(db_connection)
        analyst = AuthenticatedContext(
            session_id="s-1",
            user_id="u-1",
            username="analyst",
            display_name="Analyst",
            device_id="d-1",
            roles=frozenset({Role.ANALYST}),
            permissions=permissions_for_roles({Role.ANALYST}),
        )
        owner = AuthenticatedContext(
            session_id="s-2",
            user_id="u-2",
            username="owner",
            display_name="Owner",
            device_id="d-1",
            roles=frozenset({Role.OWNER}),
            permissions=permissions_for_roles({Role.OWNER}),
        )
        ent = EnterpriseService(
            enterprise_repo=SqliteEnterpriseRepository(db_connection),
            assignment_repo=SqliteAssignmentRepository(db_connection),
            document_repo=SqliteDocumentRepository(db_connection),
            blob_store=LocalDocumentBlobStore(tmp_path / "docs"),
            audit_logger=audit,
        ).create_enterprise(owner, code="RK-1", name="Risk Test")

        ds_repo = SqliteFeatureDatasetRepository(db_connection)
        dataset = FeatureDataset(
            id=new_id(),
            enterprise_id=ent.id,
            version_tag="v1",
            content_sha256="f" * 64,
            row_count=2,
            period_start="2026-01-01",
            period_end="2026-02-28",
            feature_columns=("month", "income_minor", "expense_minor", "net_cash_flow_minor"),
            rows=(
                {
                    "month": "2026-01",
                    "income_minor": 10000,
                    "expense_minor": 20000,
                    "net_cash_flow_minor": -10000,
                },
                {
                    "month": "2026-02",
                    "income_minor": 15000,
                    "expense_minor": 18000,
                    "net_cash_flow_minor": -3000,
                },
            ),
            metadata={"data_stale": True},
            created_at=utc_now_iso(),
        )
        ds_repo.save(dataset)

        service = RiskService(
            dataset_repo=ds_repo,
            risk_repo=SqliteRiskAssessmentRepository(db_connection),
            audit_logger=audit,
            classifier=_StubClassifier(),
        )
        result = service.assess_risk(
            analyst,
            enterprise_id=ent.id,
            dataset_id=dataset.id,
            outstanding_loan_minor=50000,
        )
        assert result.level == RiskLevel.HIGH
        assert result.score >= 70
        assert any(f.code == "NEGATIVE_NET_CASH_FLOW" for f in result.factors)
        assert any(f.source == "model" for f in result.factors)
        assert len(result.recommendations) >= 2
        assert all("human review" in r.disclaimer.lower() for r in result.recommendations)

        listed = service.list_assessments(analyst, ent.id)
        assert len(listed) == 1
        assert listed[0].id == result.id
