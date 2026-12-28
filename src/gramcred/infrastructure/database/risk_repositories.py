"""SQLite persistence for traceable risk assessments."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from gramcred.domain.entities.risk import (
    Recommendation,
    RiskAssessment,
    RiskFactor,
    RiskLevel,
)
from gramcred.domain.ports.risk import RiskAssessmentRepository
from gramcred.infrastructure.database.engine import connection_read, transaction
from gramcred.infrastructure.database.repositories import SqliteRepository

if TYPE_CHECKING:
    import sqlite3


class SqliteRiskAssessmentRepository(SqliteRepository, RiskAssessmentRepository):
    """Stores risk assessments with full factor and recommendation provenance."""

    def save(self, assessment: RiskAssessment) -> None:
        factors_json = json.dumps(
            [
                {
                    "code": f.code,
                    "label": f.label,
                    "points": f.points,
                    "evidence": f.evidence,
                    "source": f.source,
                }
                for f in assessment.factors
            ],
            separators=(",", ":"),
        )
        recs_json = json.dumps(
            [
                {
                    "reason": r.reason,
                    "evidence": r.evidence,
                    "confidence": r.confidence,
                    "time_window": r.time_window,
                    "disclaimer": r.disclaimer,
                }
                for r in assessment.recommendations
            ],
            separators=(",", ":"),
        )
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO risk_assessments (
                    id, enterprise_id, dataset_id, score, level,
                    engine_name, engine_version, factors_json,
                    recommendations_json, metadata_json, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assessment.id,
                    assessment.enterprise_id,
                    assessment.dataset_id,
                    assessment.score,
                    assessment.level.value,
                    assessment.engine_name,
                    assessment.engine_version,
                    factors_json,
                    recs_json,
                    json.dumps(assessment.metadata, sort_keys=True, separators=(",", ":")),
                    assessment.created_by,
                    assessment.created_at,
                ),
            )

    def list_for_enterprise(self, enterprise_id: str, *, limit: int = 50) -> list[RiskAssessment]:
        bounded_limit = max(1, min(int(limit), 200))
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, enterprise_id, dataset_id, score, level,
                       engine_name, engine_version, factors_json,
                       recommendations_json, metadata_json, created_by, created_at
                FROM risk_assessments
                WHERE enterprise_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (enterprise_id, bounded_limit),
            ).fetchall()
        return [self._row_to_assessment(r) for r in rows]

    def get_latest_for_enterprises(self, enterprise_ids: list[str]) -> dict[str, RiskAssessment]:
        """Return latest risk assessment per enterprise ID using batched window queries."""
        unique_ids = list(dict.fromkeys(enterprise_ids))
        if not unique_ids:
            return {}
        result: dict[str, RiskAssessment] = {}
        chunk_size = 400
        with connection_read(self._conn):
            for start in range(0, len(unique_ids), chunk_size):
                chunk = unique_ids[start : start + chunk_size]
                placeholders = ", ".join("?" for _ in chunk)
                rows = self._conn.execute(
                    f"""
                    SELECT id, enterprise_id, dataset_id, score, level,
                           engine_name, engine_version, factors_json,
                           recommendations_json, metadata_json, created_by, created_at
                    FROM (
                        SELECT id, enterprise_id, dataset_id, score, level,
                               engine_name, engine_version, factors_json,
                               recommendations_json, metadata_json, created_by, created_at,
                               ROW_NUMBER() OVER (
                                   PARTITION BY enterprise_id
                                   ORDER BY created_at DESC, id DESC
                               ) AS rn
                        FROM risk_assessments
                        WHERE enterprise_id IN ({placeholders})
                    )
                    WHERE rn = 1
                    """,
                    tuple(chunk),
                ).fetchall()
                for row in rows:
                    assessment = self._row_to_assessment(row)
                    result[assessment.enterprise_id] = assessment
        return result

    def count_latest_by_level(self) -> dict[str, int]:
        """Count enterprises by their latest risk level without loading JSON payloads."""
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT level, COUNT(*) AS cnt
                FROM (
                    SELECT level,
                           ROW_NUMBER() OVER (
                               PARTITION BY enterprise_id
                               ORDER BY created_at DESC, id DESC
                           ) AS rn
                    FROM risk_assessments
                )
                WHERE rn = 1
                GROUP BY level
                """
            ).fetchall()
        return {str(row["level"]): int(row["cnt"]) for row in rows}

    @staticmethod
    def _row_to_assessment(row: sqlite3.Row) -> RiskAssessment:
        factors = tuple(
            RiskFactor(
                code=str(f["code"]),
                label=str(f["label"]),
                points=int(f["points"]),
                evidence=str(f["evidence"]),
                source=str(f["source"]),
            )
            for f in json.loads(str(row["factors_json"]))
        )
        recs = tuple(
            Recommendation(
                reason=str(r["reason"]),
                evidence=str(r["evidence"]),
                confidence=str(r["confidence"]),
                time_window=str(r["time_window"]),
                disclaimer=str(r["disclaimer"]),
            )
            for r in json.loads(str(row["recommendations_json"]))
        )
        return RiskAssessment(
            id=str(row["id"]),
            enterprise_id=str(row["enterprise_id"]),
            dataset_id=str(row["dataset_id"]),
            score=int(row["score"]),
            level=RiskLevel(str(row["level"])),
            engine_name=str(row["engine_name"]),
            engine_version=str(row["engine_version"]),
            factors=factors,
            recommendations=recs,
            metadata=json.loads(str(row["metadata_json"])),
            created_by=str(row["created_by"]),
            created_at=str(row["created_at"]),
        )
