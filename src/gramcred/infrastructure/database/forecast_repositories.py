"""SQLite persistence for forecast runs and horizon predictions."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from gramcred.domain.entities.forecasting import (
    ForecastMetrics,
    ForecastPoint,
    ForecastRun,
    ForecastRunMeta,
)
from gramcred.domain.ports.forecasting import ForecastRepository
from gramcred.domain.value_objects import new_id
from gramcred.infrastructure.database.engine import connection_read, transaction
from gramcred.infrastructure.database.repositories import SqliteRepository

if TYPE_CHECKING:
    import sqlite3


class SqliteForecastRepository(SqliteRepository, ForecastRepository):
    """Stores forecast runs and linked horizon points atomically."""

    def save_run(self, run: ForecastRun) -> None:
        metrics_json = (
            json.dumps(
                {
                    "mae_minor": run.metrics.mae_minor,
                    "rmse_minor": run.metrics.rmse_minor,
                    "mape_pct": run.metrics.mape_pct,
                    "eval_periods": run.metrics.eval_periods,
                }
            )
            if run.metrics is not None
            else None
        )
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO forecast_runs (
                    id, enterprise_id, dataset_id, dataset_sha256,
                    model_name, model_version, horizon_months,
                    data_quality_note, metrics_json, metadata_json,
                    created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.id,
                    run.enterprise_id,
                    run.dataset_id,
                    run.dataset_sha256,
                    run.model_name,
                    run.model_version,
                    run.horizon_months,
                    run.data_quality_note,
                    metrics_json,
                    json.dumps(run.metadata, sort_keys=True, separators=(",", ":")),
                    run.created_by,
                    run.created_at,
                ),
            )
            for pt in run.points:
                self._conn.execute(
                    """
                    INSERT INTO forecasts (
                        id, run_id, period, horizon_step,
                        point_estimate_minor, lower_bound_minor, upper_bound_minor
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_id(),
                        run.id,
                        pt.period,
                        pt.horizon_step,
                        pt.point_estimate_minor,
                        pt.lower_bound_minor,
                        pt.upper_bound_minor,
                    ),
                )

    def get_run(self, run_id: str) -> ForecastRun | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, enterprise_id, dataset_id, dataset_sha256,
                       model_name, model_version, horizon_months,
                       data_quality_note, metrics_json, metadata_json,
                       created_by, created_at
                FROM forecast_runs
                WHERE id = ?
                """,
                (run_id,),
            ).fetchone()
            return self._build_run(row) if row is not None else None

    def list_runs(self, enterprise_id: str, *, limit: int = 50) -> list[ForecastRun]:
        bounded_limit = max(1, min(int(limit), 200))
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, enterprise_id, dataset_id, dataset_sha256,
                       model_name, model_version, horizon_months,
                       data_quality_note, metrics_json, metadata_json,
                       created_by, created_at
                FROM forecast_runs
                WHERE enterprise_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (enterprise_id, bounded_limit),
            ).fetchall()
            return [self._build_run(r) for r in rows]

    def get_latest_meta_for_enterprises(
        self,
        enterprise_ids: list[str],
    ) -> dict[str, ForecastRunMeta]:
        """Return lightweight latest forecast run metadata without loading forecast points."""
        unique_ids = list(dict.fromkeys(enterprise_ids))
        if not unique_ids:
            return {}
        result: dict[str, ForecastRunMeta] = {}
        chunk_size = 400
        with connection_read(self._conn):
            for start in range(0, len(unique_ids), chunk_size):
                chunk = unique_ids[start : start + chunk_size]
                placeholders = ", ".join("?" for _ in chunk)
                rows = self._conn.execute(
                    f"""
                    SELECT id, enterprise_id, model_name, model_version, horizon_months, created_at
                    FROM (
                        SELECT id, enterprise_id, model_name, model_version, horizon_months, created_at,
                               ROW_NUMBER() OVER (
                                   PARTITION BY enterprise_id
                                   ORDER BY created_at DESC, id DESC
                               ) AS rn
                        FROM forecast_runs
                        WHERE enterprise_id IN ({placeholders})
                    )
                    WHERE rn = 1
                    """,
                    tuple(chunk),
                ).fetchall()
                for row in rows:
                    eid = str(row["enterprise_id"])
                    result[eid] = ForecastRunMeta(
                        id=str(row["id"]),
                        enterprise_id=eid,
                        model_name=str(row["model_name"]),
                        model_version=str(row["model_version"]),
                        horizon_months=int(row["horizon_months"]),
                        created_at=str(row["created_at"]),
                    )
        return result

    def _build_run(self, row: sqlite3.Row) -> ForecastRun:
        run_id = str(row["id"])
        with connection_read(self._conn):
            pt_rows = self._conn.execute(
                """
                SELECT period, horizon_step, point_estimate_minor,
                       lower_bound_minor, upper_bound_minor
                FROM forecasts
                WHERE run_id = ?
                ORDER BY horizon_step ASC
                """,
                (run_id,),
            ).fetchall()
        points = tuple(
            ForecastPoint(
                period=str(p["period"]),
                horizon_step=int(p["horizon_step"]),
                point_estimate_minor=int(p["point_estimate_minor"]),
                lower_bound_minor=int(p["lower_bound_minor"]),
                upper_bound_minor=int(p["upper_bound_minor"]),
            )
            for p in pt_rows
        )
        metrics: ForecastMetrics | None = None
        if row["metrics_json"] is not None:
            m = json.loads(str(row["metrics_json"]))
            metrics = ForecastMetrics(
                mae_minor=float(m["mae_minor"]),
                rmse_minor=float(m["rmse_minor"]),
                mape_pct=float(m["mape_pct"]) if m["mape_pct"] is not None else None,
                eval_periods=int(m["eval_periods"]),
            )
        return ForecastRun(
            id=run_id,
            enterprise_id=str(row["enterprise_id"]),
            dataset_id=str(row["dataset_id"]),
            dataset_sha256=str(row["dataset_sha256"]),
            model_name=str(row["model_name"]),
            model_version=str(row["model_version"]),
            horizon_months=int(row["horizon_months"]),
            data_quality_note=str(row["data_quality_note"]),
            metrics=metrics,
            points=points,
            metadata=json.loads(str(row["metadata_json"])),
            created_by=str(row["created_by"]),
            created_at=str(row["created_at"]),
        )
