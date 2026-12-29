"""SQLite adapters for observations and versioned feature datasets."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from gramcred.domain.entities.pipeline import (
    CommodityObservation,
    CropObservation,
    FeatureDataset,
    WeatherObservation,
)
from gramcred.domain.ports.pipeline import (
    FeatureDatasetRepository,
    ObservationRepository,
)
from gramcred.infrastructure.database.engine import connection_read, transaction
from gramcred.infrastructure.database.repositories import SqliteRepository

if TYPE_CHECKING:
    import sqlite3


class SqliteObservationRepository(SqliteRepository, ObservationRepository):
    """Idempotent SQLite persistence for external/synthetic observations."""

    def save_weather(self, items: list[WeatherObservation]) -> int:
        saved = 0
        with transaction(self._conn):
            for item in items:
                cur = self._conn.execute(
                    """
                    INSERT OR IGNORE INTO weather_observations (
                        id, location_key, observed_on, rainfall_mm,
                        temp_min_c, temp_max_c, source, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.id,
                        item.location_key,
                        item.observed_on,
                        item.rainfall_mm,
                        item.temp_min_c,
                        item.temp_max_c,
                        item.source,
                        item.created_at,
                    ),
                )
                saved += cur.rowcount
        return saved

    def list_weather(
        self,
        location_key: str,
        start_date: str,
        end_date: str,
    ) -> list[WeatherObservation]:
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, location_key, observed_on, rainfall_mm,
                       temp_min_c, temp_max_c, source, created_at
                FROM weather_observations
                WHERE location_key = ? AND observed_on >= ? AND observed_on <= ?
                ORDER BY observed_on ASC
                """,
                (location_key, start_date, end_date),
            ).fetchall()
        return [
            WeatherObservation(
                id=str(r["id"]),
                location_key=str(r["location_key"]),
                observed_on=str(r["observed_on"]),
                rainfall_mm=float(r["rainfall_mm"]),
                temp_min_c=float(r["temp_min_c"]),
                temp_max_c=float(r["temp_max_c"]),
                source=str(r["source"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def save_commodities(self, items: list[CommodityObservation]) -> int:
        saved = 0
        with transaction(self._conn):
            for item in items:
                cur = self._conn.execute(
                    """
                    INSERT OR IGNORE INTO commodity_observations (
                        id, commodity, market, observed_on,
                        price_per_unit_minor, unit, currency, source, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.id,
                        item.commodity,
                        item.market,
                        item.observed_on,
                        item.price_per_unit_minor,
                        item.unit,
                        item.currency,
                        item.source,
                        item.created_at,
                    ),
                )
                saved += cur.rowcount
        return saved

    def list_commodities(
        self,
        commodity: str,
        start_date: str,
        end_date: str,
    ) -> list[CommodityObservation]:
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, commodity, market, observed_on,
                       price_per_unit_minor, unit, currency, source, created_at
                FROM commodity_observations
                WHERE commodity = ? AND observed_on >= ? AND observed_on <= ?
                ORDER BY observed_on ASC
                """,
                (commodity, start_date, end_date),
            ).fetchall()
        return [
            CommodityObservation(
                id=str(r["id"]),
                commodity=str(r["commodity"]),
                market=str(r["market"]),
                observed_on=str(r["observed_on"]),
                price_per_unit_minor=int(r["price_per_unit_minor"]),
                unit=str(r["unit"]),
                currency=str(r["currency"]),
                source=str(r["source"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def save_crops(self, items: list[CropObservation]) -> int:
        saved = 0
        with transaction(self._conn):
            for item in items:
                cur = self._conn.execute(
                    """
                    INSERT OR IGNORE INTO crop_observations (
                        id, crop, location_key, season, observed_on,
                        yield_index, condition, source, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.id,
                        item.crop,
                        item.location_key,
                        item.season,
                        item.observed_on,
                        item.yield_index,
                        item.condition,
                        item.source,
                        item.created_at,
                    ),
                )
                saved += cur.rowcount
        return saved

    def list_crops(self, location_key: str) -> list[CropObservation]:
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, crop, location_key, season, observed_on,
                       yield_index, condition, source, created_at
                FROM crop_observations
                WHERE location_key = ?
                ORDER BY observed_on ASC
                """,
                (location_key,),
            ).fetchall()
        return [
            CropObservation(
                id=str(r["id"]),
                crop=str(r["crop"]),
                location_key=str(r["location_key"]),
                season=str(r["season"]),
                observed_on=str(r["observed_on"]),
                yield_index=float(r["yield_index"]),
                condition=str(r["condition"]),
                source=str(r["source"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]


class SqliteFeatureDatasetRepository(SqliteRepository, FeatureDatasetRepository):
    """SQLite persistence for immutable versioned feature datasets."""

    def save(self, dataset: FeatureDataset) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO feature_datasets (
                    id, enterprise_id, version_tag, content_sha256,
                    row_count, period_start, period_end,
                    columns_json, rows_json, metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset.id,
                    dataset.enterprise_id,
                    dataset.version_tag,
                    dataset.content_sha256,
                    dataset.row_count,
                    dataset.period_start,
                    dataset.period_end,
                    json.dumps(list(dataset.feature_columns)),
                    json.dumps(list(dataset.rows), sort_keys=True, separators=(",", ":")),
                    json.dumps(dataset.metadata, sort_keys=True, separators=(",", ":")),
                    dataset.created_at,
                ),
            )

    def get_by_id(self, dataset_id: str) -> FeatureDataset | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, enterprise_id, version_tag, content_sha256,
                       row_count, period_start, period_end,
                       columns_json, rows_json, metadata_json, created_at
                FROM feature_datasets
                WHERE id = ?
                """,
                (dataset_id,),
            ).fetchone()
        return self._row_to_dataset(row) if row is not None else None

    def list_for_enterprise(self, enterprise_id: str, *, limit: int = 50) -> list[FeatureDataset]:
        bounded_limit = max(1, min(int(limit), 200))
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, enterprise_id, version_tag, content_sha256,
                       row_count, period_start, period_end,
                       columns_json, rows_json, metadata_json, created_at
                FROM feature_datasets
                WHERE enterprise_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (enterprise_id, bounded_limit),
            ).fetchall()
        return [self._row_to_dataset(r) for r in rows]

    @staticmethod
    def _row_to_dataset(row: sqlite3.Row) -> FeatureDataset:
        return FeatureDataset(
            id=str(row["id"]),
            enterprise_id=str(row["enterprise_id"]),
            version_tag=str(row["version_tag"]),
            content_sha256=str(row["content_sha256"]),
            row_count=int(row["row_count"]),
            period_start=str(row["period_start"]),
            period_end=str(row["period_end"]),
            feature_columns=tuple(json.loads(str(row["columns_json"]))),
            rows=tuple(json.loads(str(row["rows_json"]))),
            metadata=json.loads(str(row["metadata_json"])),
            created_at=str(row["created_at"]),
        )
