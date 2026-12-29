"""Application service for reproducible forecasting runs with RBAC and provenance."""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from gramcred.domain.entities.forecasting import ForecastRun, ForecastRunMeta
from gramcred.domain.entities.identity import AuthorizationError, Permission
from gramcred.domain.value_objects import new_id, utc_now_iso
from gramcred.infrastructure.ml.forecasting_models import evaluate_backtest

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.domain.entities.pipeline import FeatureDataset
    from gramcred.domain.ports import AuditLogger
    from gramcred.domain.ports.forecasting import ForecastModel, ForecastRepository
    from gramcred.domain.ports.pipeline import FeatureDatasetRepository

logger = structlog.get_logger("gramcred.forecasting")


class ForecastingService:
    """Executes forecasting models against versioned feature datasets."""

    def __init__(
        self,
        *,
        dataset_repo: FeatureDatasetRepository,
        forecast_repo: ForecastRepository,
        default_model: ForecastModel,
        audit_logger: AuditLogger,
    ) -> None:
        self._dataset_repo = dataset_repo
        self._forecast_repo = forecast_repo
        self._default_model = default_model
        self._audit_logger = audit_logger

    def require_run_permission(self, actor: AuthenticatedContext) -> None:
        """Enforce and audit ``Permission.FORECAST_RUN`` (DbExecutor lane)."""
        self._require_permission(actor, Permission.FORECAST_RUN)

    def compute_forecast_run(
        self,
        actor: AuthenticatedContext,
        *,
        enterprise_id: str,
        dataset: FeatureDataset,
        target_column: str = "net_cash_flow_minor",
        horizon_months: int = 3,
        model: ForecastModel | None = None,
    ) -> ForecastRun:
        """Execute forecasting model and backtest evaluation purely in memory (zero SQLite)."""
        if Permission.FORECAST_RUN not in actor.permissions:
            raise AuthorizationError(f"Missing required permission: {Permission.FORECAST_RUN.value}")
        if dataset.enterprise_id != enterprise_id:
            raise ValueError(f"Feature dataset not found: {dataset.id}")

        series: list[tuple[str, int]] = [
            (str(row["month"]), int(row[target_column]))
            for row in dataset.rows
            if target_column in row
        ]
        chosen = model or self._default_model
        points = chosen.forecast(series, horizon_months=horizon_months)
        eval_window = min(2, max(0, len(series) - 2))
        metrics = (
            evaluate_backtest(chosen, series, eval_periods=eval_window)
            if eval_window > 0
            else None
        )

        quality_note = (
            "Advisory baseline forecast — "
            + ("external data stale; " if dataset.metadata.get("data_stale") else "")
            + f"trained on {len(series)} monthly period(s)."
        )
        return ForecastRun(
            id=new_id(),
            enterprise_id=enterprise_id,
            dataset_id=dataset.id,
            dataset_sha256=dataset.content_sha256,
            model_name=chosen.name,
            model_version=chosen.version,
            horizon_months=horizon_months,
            data_quality_note=quality_note,
            metrics=metrics,
            points=tuple(points),
            created_by=f"user:{actor.user_id}",
            created_at=utc_now_iso(),
            metadata={"target_column": target_column, "dataset_version": dataset.version_tag},
        )

    def save_forecast_run(
        self,
        actor: AuthenticatedContext,
        run: ForecastRun,
    ) -> ForecastRun:
        """Persist a computed ``ForecastRun`` and record audit provenance (DbExecutor lane)."""
        self._require_permission(actor, Permission.FORECAST_RUN)
        self._forecast_repo.save_run(run)
        self._audit_logger.record(
            event_type="forecast.run_created",
            actor=f"user:{actor.user_id}",
            entity_type="forecast_run",
            entity_id=run.id,
            summary=f"Generated {run.horizon_months}-month forecast using {run.model_name}",
            metadata={
                "enterprise_id": run.enterprise_id,
                "dataset_id": run.dataset_id,
                "dataset_sha256": run.dataset_sha256,
                "model_version": run.model_version,
            },
        )
        logger.info("forecast.run_created", run_id=run.id, model=run.model_name)
        return run

    def run_forecast(
        self,
        actor: AuthenticatedContext,
        *,
        enterprise_id: str,
        dataset_id: str,
        target_column: str = "net_cash_flow_minor",
        horizon_months: int = 3,
        model: ForecastModel | None = None,
    ) -> ForecastRun:
        """Generate and persist a forecast run linked to its exact dataset version."""
        self._require_permission(actor, Permission.FORECAST_RUN)
        dataset = self._dataset_repo.get_by_id(dataset_id)
        if dataset is None or dataset.enterprise_id != enterprise_id:
            raise ValueError(f"Feature dataset not found: {dataset_id}")

        run = self.compute_forecast_run(
            actor,
            enterprise_id=enterprise_id,
            dataset=dataset,
            target_column=target_column,
            horizon_months=horizon_months,
            model=model,
        )
        return self.save_forecast_run(actor, run)

    def list_runs(
        self,
        actor: AuthenticatedContext,
        enterprise_id: str,
        *,
        limit: int = 50,
    ) -> list[ForecastRun]:
        """List persisted forecast runs for an enterprise."""
        self._require_permission(actor, Permission.FORECAST_READ)
        return self._forecast_repo.list_runs(enterprise_id, limit=limit)

    def get_latest_meta_batch(
        self,
        actor: AuthenticatedContext,
        enterprise_ids: list[str],
    ) -> dict[str, ForecastRunMeta]:
        """Return lightweight latest forecast metadata per enterprise ID."""
        self._require_permission(actor, Permission.FORECAST_READ)
        return self._forecast_repo.get_latest_meta_for_enterprises(enterprise_ids)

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
