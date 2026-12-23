"""Integration tests for forecasting models, backtesting, provenance, and RBAC."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.forecasting_service import ForecastingService
from gramcred.domain.entities.identity import (
    AuthenticatedContext,
    AuthorizationError,
    Role,
    permissions_for_roles,
)
from gramcred.domain.entities.pipeline import FeatureDataset
from gramcred.domain.value_objects import new_id, utc_now_iso
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.database.enterprise_repositories import (
    SqliteAssignmentRepository,
    SqliteDocumentRepository,
    SqliteEnterpriseRepository,
)
from gramcred.infrastructure.database.forecast_repositories import SqliteForecastRepository
from gramcred.infrastructure.database.pipeline_repositories import SqliteFeatureDatasetRepository
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.ml import MovingAverageForecastModel
from gramcred.infrastructure.storage import LocalDocumentBlobStore

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path


def _actor(role: Role) -> AuthenticatedContext:
    roles = frozenset({role})
    return AuthenticatedContext(
        session_id="s-1",
        user_id=f"u-{role.value}",
        username=role.value,
        display_name=role.value,
        device_id="d-1",
        roles=roles,
        permissions=permissions_for_roles(roles),
    )


@pytest.mark.integration
class TestForecastingService:
    """Tests reproducibility, uncertainty intervals, backtest metrics, and RBAC."""

    def test_forecast_run_persistence_metrics_and_rbac(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        initialize_schema(db_connection)
        audit = SqliteAuditLogger(db_connection)
        owner = _actor(Role.OWNER)
        auditor = _actor(Role.READ_ONLY_AUDITOR)

        ent = EnterpriseService(
            enterprise_repo=SqliteEnterpriseRepository(db_connection),
            assignment_repo=SqliteAssignmentRepository(db_connection),
            document_repo=SqliteDocumentRepository(db_connection),
            blob_store=LocalDocumentBlobStore(tmp_path / "docs"),
            audit_logger=audit,
        ).create_enterprise(owner, code="FC-1", name="Forecast Farm")

        ds_repo = SqliteFeatureDatasetRepository(db_connection)
        rows = tuple(
            {"month": f"2026-{m:02d}", "net_cash_flow_minor": 100000 + m * 5000}
            for m in range(1, 7)
        )
        dataset = FeatureDataset(
            id=new_id(),
            enterprise_id=ent.id,
            version_tag="v1",
            content_sha256="abc123" * 10,
            row_count=len(rows),
            period_start="2026-01-01",
            period_end="2026-06-30",
            feature_columns=("month", "net_cash_flow_minor"),
            rows=rows,
            created_at=utc_now_iso(),
        )
        ds_repo.save(dataset)

        service = ForecastingService(
            dataset_repo=ds_repo,
            forecast_repo=SqliteForecastRepository(db_connection),
            default_model=MovingAverageForecastModel(window=3),
            audit_logger=audit,
        )

        # Read-only auditor cannot execute forecast runs.
        with pytest.raises(AuthorizationError):
            service.run_forecast(auditor, enterprise_id=ent.id, dataset_id=dataset.id)

        run = service.run_forecast(
            owner,
            enterprise_id=ent.id,
            dataset_id=dataset.id,
            horizon_months=3,
        )
        assert run.dataset_sha256 == dataset.content_sha256
        assert len(run.points) == 3
        assert [p.period for p in run.points] == ["2026-07", "2026-08", "2026-09"]
        assert all(p.lower_bound_minor <= p.point_estimate_minor <= p.upper_bound_minor for p in run.points)
        assert run.metrics is not None and run.metrics.eval_periods == 2

        listed = service.list_runs(auditor, ent.id)
        assert len(listed) == 1
        assert listed[0].id == run.id
