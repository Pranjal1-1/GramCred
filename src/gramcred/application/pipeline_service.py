"""Data pipeline service: synthetic seasonal data, connectors, and versioned features.

Implements FR-006, FR-007, and FR-008 with strict offline-first graceful
degradation (external connectors from public-apis per ADR-012 are optional
replaceable adapters). Feature datasets carry deterministic SHA-256 hashes
for reproducible forecasting and risk scoring.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

import structlog

from gramcred.domain.entities.financial import TransactionType
from gramcred.domain.entities.pipeline import (
    CommodityObservation,
    CropObservation,
    FeatureDataset,
    WeatherObservation,
)
from gramcred.domain.value_objects import new_id, utc_now_iso

if TYPE_CHECKING:
    from gramcred.domain.entities.financial import Transaction
    from gramcred.domain.ports.financial import TransactionRepository
    from gramcred.domain.ports.pipeline import (
        CommodityConnector,
        CropConnector,
        FeatureDatasetRepository,
        ObservationRepository,
        WeatherConnector,
    )

logger = structlog.get_logger("gramcred.pipeline")


@dataclass(frozen=True)
class FeatureDatasetInputs:
    """Immutable DTO carrying SQLite inputs from DbExecutor to TaskRunner."""

    enterprise_id: str
    location_key: str
    commodity: str
    start_date: str
    end_date: str
    version_tag: str
    stale_flag: bool
    transactions: tuple[Transaction, ...]
    weather: tuple[WeatherObservation, ...]
    commodities: tuple[CommodityObservation, ...]


FEATURE_COLUMNS: tuple[str, ...] = (
    "month",
    "income_minor",
    "expense_minor",
    "net_cash_flow_minor",
    "tx_count",
    "rainfall_mm_sum",
    "temp_max_c_avg",
    "commodity_price_minor_avg",
    "data_stale",
)


def _month_key(iso_date: str) -> str:
    return iso_date[:7]


def _canonical_dataset_sha256(rows: list[dict[str, Any]]) -> str:
    payload = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def generate_synthetic_weather(
    location_key: str,
    start_date: date,
    days: int,
    *,
    seed: int = 42,
) -> list[WeatherObservation]:
    """Generate deterministic monsoon-aware synthetic weather observations."""
    rng = random.Random(seed)
    now = utc_now_iso()
    items: list[WeatherObservation] = []
    for i in range(days):
        day = start_date + timedelta(days=i)
        # Peak monsoon seasonality around July/August (month 7-8).
        seasonal = max(0.0, math.sin((day.month - 4) * math.pi / 6.0))
        rainfall = round(max(0.0, seasonal * 22.0 + rng.gauss(0.0, 4.0)), 2)
        temp_base = 24.0 + 8.0 * math.sin((day.month - 2) * math.pi / 6.0)
        temp_min = round(temp_base - 5.0 + rng.uniform(-1.5, 1.5), 1)
        temp_max = round(temp_base + 5.0 + rng.uniform(-1.5, 1.5), 1)
        items.append(
            WeatherObservation(
                id=new_id(),
                location_key=location_key,
                observed_on=day.isoformat(),
                rainfall_mm=rainfall,
                temp_min_c=temp_min,
                temp_max_c=temp_max,
                source="synthetic",
                created_at=now,
            )
        )
    return items


def generate_synthetic_commodities(
    commodity: str,
    market: str,
    start_date: date,
    days: int,
    *,
    base_price_minor: int = 240000,
    seed: int = 42,
) -> list[CommodityObservation]:
    """Generate deterministic seasonal commodity price observations."""
    rng = random.Random(seed)
    now = utc_now_iso()
    items: list[CommodityObservation] = []
    for i in range(days):
        day = start_date + timedelta(days=i)
        seasonal_factor = 1.0 + 0.12 * math.sin(day.month * math.pi / 6.0)
        noise = rng.uniform(-0.03, 0.03)
        price = max(100, round(base_price_minor * (seasonal_factor + noise)))
        items.append(
            CommodityObservation(
                id=new_id(),
                commodity=commodity,
                market=market,
                observed_on=day.isoformat(),
                price_per_unit_minor=price,
                unit="quintal",
                currency="INR",
                source="synthetic",
                created_at=now,
            )
        )
    return items


def generate_synthetic_crops(
    crop: str,
    location_key: str,
    seasons: list[tuple[str, str]],
    *,
    seed: int = 42,
) -> list[CropObservation]:
    """Generate deterministic seasonal crop yield observations."""
    rng = random.Random(seed)
    now = utc_now_iso()
    conditions = ("good", "moderate", "strong")
    items: list[CropObservation] = []
    for season_name, observed_on in seasons:
        yield_idx = round(0.8 + rng.random() * 0.5, 3)
        items.append(
            CropObservation(
                id=new_id(),
                crop=crop,
                location_key=location_key,
                season=season_name,
                observed_on=observed_on,
                yield_index=yield_idx,
                condition=rng.choice(conditions),
                source="synthetic",
                created_at=now,
            )
        )
    return items


class DataPipelineService:
    """Coordinates external/synthetic ingestion and reproducible feature builds."""

    def __init__(
        self,
        *,
        obs_repo: ObservationRepository,
        dataset_repo: FeatureDatasetRepository,
        tx_repo: TransactionRepository,
        weather_connector: WeatherConnector | None = None,
        commodity_connector: CommodityConnector | None = None,
        crop_connector: CropConnector | None = None,
    ) -> None:
        self._obs_repo = obs_repo
        self._dataset_repo = dataset_repo
        self._tx_repo = tx_repo
        self._weather_connector = weather_connector
        self._commodity_connector = commodity_connector
        self._crop_connector = crop_connector

    def sync_weather(self, location_key: str, start_date: str, end_date: str) -> tuple[int, bool]:
        """Fetch weather observations safely; returns ``(saved_count, stale)``."""
        if self._weather_connector is None:
            return 0, True
        try:
            items = self._weather_connector.fetch(location_key, start_date, end_date)
            return self._obs_repo.save_weather(items), False
        except Exception:
            logger.warning("pipeline.weather_unavailable", location_key=location_key)
            return 0, True

    def sync_commodities(
        self,
        commodity: str,
        market: str,
        start_date: str,
        end_date: str,
    ) -> tuple[int, bool]:
        """Fetch commodity prices safely; returns ``(saved_count, stale)``."""
        if self._commodity_connector is None:
            return 0, True
        try:
            items = self._commodity_connector.fetch(commodity, market, start_date, end_date)
            return self._obs_repo.save_commodities(items), False
        except Exception:
            logger.warning("pipeline.commodity_unavailable", commodity=commodity)
            return 0, True

    def sync_crops(self, crop: str, location_key: str, season: str) -> tuple[int, bool]:
        """Fetch crop observations safely; returns ``(saved_count, stale)``."""
        if self._crop_connector is None:
            return 0, True
        try:
            items = self._crop_connector.fetch(crop, location_key, season)
            return self._obs_repo.save_crops(items), False
        except Exception:
            logger.warning("pipeline.crop_unavailable", crop=crop)
            return 0, True

    def load_feature_inputs(
        self,
        *,
        enterprise_id: str,
        location_key: str,
        commodity: str,
        start_date: str,
        end_date: str,
        version_tag: str = "v1",
        stale_flag: bool = False,
    ) -> FeatureDatasetInputs:
        """Read all SQLite inputs into an immutable DTO (DbExecutor lane only)."""
        txs = self._tx_repo.list_for_enterprise(
            enterprise_id,
            from_date=start_date,
            to_date=end_date,
            limit=5000,
        )
        weather = self._obs_repo.list_weather(location_key, start_date, end_date)
        commodities = self._obs_repo.list_commodities(commodity, start_date, end_date)
        return FeatureDatasetInputs(
            enterprise_id=enterprise_id,
            location_key=location_key,
            commodity=commodity,
            start_date=start_date,
            end_date=end_date,
            version_tag=version_tag,
            stale_flag=stale_flag,
            transactions=tuple(txs),
            weather=tuple(weather),
            commodities=tuple(commodities),
        )

    @staticmethod
    def compute_feature_dataset(inputs: FeatureDatasetInputs) -> FeatureDataset:
        """Compute deterministic monthly feature rows and SHA-256 hash (pure CPU; zero SQLite)."""
        txs = inputs.transactions
        reversed_ids = {t.reversal_of_id for t in txs if t.reversal_of_id is not None}
        effective = [
            t for t in txs if t.tx_type != TransactionType.REVERSAL and t.id not in reversed_ids
        ]

        income_by_m: dict[str, int] = defaultdict(int)
        expense_by_m: dict[str, int] = defaultdict(int)
        tx_count_by_m: dict[str, int] = defaultdict(int)
        rain_by_m: dict[str, float] = defaultdict(float)
        tmax_by_m: dict[str, list[float]] = defaultdict(list)
        price_by_m: dict[str, list[int]] = defaultdict(list)
        months: set[str] = set()

        for tx in effective:
            m = _month_key(tx.occurred_on)
            months.add(m)
            tx_count_by_m[m] += 1
            if tx.tx_type == TransactionType.INCOME:
                income_by_m[m] += tx.amount_minor
            elif tx.tx_type == TransactionType.EXPENSE:
                expense_by_m[m] += tx.amount_minor

        for w in inputs.weather:
            m = _month_key(w.observed_on)
            months.add(m)
            rain_by_m[m] += w.rainfall_mm
            tmax_by_m[m].append(w.temp_max_c)

        for c in inputs.commodities:
            m = _month_key(c.observed_on)
            months.add(m)
            price_by_m[m].append(c.price_per_unit_minor)

        rows: list[dict[str, Any]] = []
        for m in sorted(months):
            inc = income_by_m[m]
            exp = expense_by_m[m]
            tmax_vals = tmax_by_m[m]
            price_vals = price_by_m[m]
            rows.append(
                {
                    "month": m,
                    "income_minor": inc,
                    "expense_minor": exp,
                    "net_cash_flow_minor": inc - exp,
                    "tx_count": tx_count_by_m[m],
                    "rainfall_mm_sum": round(rain_by_m[m], 2),
                    "temp_max_c_avg": round(sum(tmax_vals) / len(tmax_vals), 2) if tmax_vals else 0.0,
                    "commodity_price_minor_avg": (
                        round(sum(price_vals) / len(price_vals)) if price_vals else 0
                    ),
                    "data_stale": bool(inputs.stale_flag),
                }
            )

        digest = _canonical_dataset_sha256(rows)
        return FeatureDataset(
            id=new_id(),
            enterprise_id=inputs.enterprise_id,
            version_tag=inputs.version_tag,
            content_sha256=digest,
            row_count=len(rows),
            period_start=inputs.start_date,
            period_end=inputs.end_date,
            feature_columns=FEATURE_COLUMNS,
            rows=tuple(rows),
            metadata={
                "location_key": inputs.location_key,
                "commodity": inputs.commodity,
                "data_stale": inputs.stale_flag,
            },
            created_at=utc_now_iso(),
        )

    def save_feature_dataset(self, dataset: FeatureDataset) -> FeatureDataset:
        """Persist a computed ``FeatureDataset`` snapshot (DbExecutor lane only)."""
        self._dataset_repo.save(dataset)
        logger.info(
            "pipeline.dataset_built",
            dataset_id=dataset.id,
            version_tag=dataset.version_tag,
            rows=dataset.row_count,
            sha256=dataset.content_sha256[:12],
        )
        return dataset

    def build_feature_dataset(
        self,
        *,
        enterprise_id: str,
        location_key: str,
        commodity: str,
        start_date: str,
        end_date: str,
        version_tag: str = "v1",
        stale_flag: bool = False,
    ) -> FeatureDataset:
        """Build and persist a deterministic, SHA-256-versioned monthly feature dataset."""
        inputs = self.load_feature_inputs(
            enterprise_id=enterprise_id,
            location_key=location_key,
            commodity=commodity,
            start_date=start_date,
            end_date=end_date,
            version_tag=version_tag,
            stale_flag=stale_flag,
        )
        dataset = self.compute_feature_dataset(inputs)
        return self.save_feature_dataset(dataset)
