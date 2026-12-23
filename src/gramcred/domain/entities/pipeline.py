"""Data pipeline domain entities: observations, connectors, and versioned features.

No framework dependencies. Supports reproducible feature engineering per
docs/02_SRS.md (FR-006, FR-007, FR-008) and ADR-012 (offline-first connectors).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class WeatherObservation:
    """Daily weather observation for a district/location."""

    id: str
    location_key: str
    observed_on: str  # YYYY-MM-DD
    rainfall_mm: float
    temp_min_c: float
    temp_max_c: float
    source: str
    created_at: str


@dataclass(frozen=True)
class CommodityObservation:
    """Daily commodity/mandi price observation."""

    id: str
    commodity: str
    market: str
    observed_on: str  # YYYY-MM-DD
    price_per_unit_minor: int
    unit: str
    currency: str
    source: str
    created_at: str


@dataclass(frozen=True)
class CropObservation:
    """Seasonal crop yield/condition observation."""

    id: str
    crop: str
    location_key: str
    season: str
    observed_on: str  # YYYY-MM-DD
    yield_index: float
    condition: str
    source: str
    created_at: str


@dataclass(frozen=True)
class FeatureDataset:
    """Immutable, versioned feature snapshot produced for forecasting/risk."""

    id: str
    enterprise_id: str
    version_tag: str
    content_sha256: str
    row_count: int
    period_start: str
    period_end: str
    feature_columns: tuple[str, ...]
    rows: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""


__all__ = [
    "CommodityObservation",
    "CropObservation",
    "FeatureDataset",
    "WeatherObservation",
]
