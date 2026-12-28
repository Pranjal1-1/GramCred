"""Forecasting domain entities and backtest evaluation metrics.

No framework dependencies. Enforces provenance, uncertainty intervals, and
data-quality context per docs/02_SRS.md (FR-009) and ADR-007.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ForecastPoint:
    """Single horizon forecast with uncertainty bounds."""

    period: str  # YYYY-MM
    horizon_step: int
    point_estimate_minor: int
    lower_bound_minor: int
    upper_bound_minor: int


@dataclass(frozen=True)
class ForecastMetrics:
    """Time-aware evaluation metrics computed on held-out future periods."""

    mae_minor: float
    rmse_minor: float
    mape_pct: float | None
    eval_periods: int


@dataclass(frozen=True)
class ForecastRun:
    """Persisted forecast execution recording full data/model provenance."""

    id: str
    enterprise_id: str
    dataset_id: str
    dataset_sha256: str
    model_name: str
    model_version: str
    horizon_months: int
    data_quality_note: str
    metrics: ForecastMetrics | None
    points: tuple[ForecastPoint, ...]
    created_by: str
    created_at: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ForecastRunMeta:
    """Lightweight metadata summary of a forecast run without loading point rows."""

    id: str
    enterprise_id: str
    model_name: str
    model_version: str
    horizon_months: int
    created_at: str


__all__ = [
    "ForecastMetrics",
    "ForecastPoint",
    "ForecastRun",
    "ForecastRunMeta",
]
