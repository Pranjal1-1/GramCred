"""Risk assessment domain entities with mandatory explanations (FR-010, FR-011, FR-012)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class RiskLevel(StrEnum):
    """Categorical risk band."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True)
class RiskThresholds:
    """Configurable deterministic risk thresholds."""

    medium_score_min: int = 35
    high_score_min: int = 70
    max_debt_to_income_ratio: float = 0.60
    min_positive_months_ratio: float = 0.50


@dataclass(frozen=True)
class RiskFactor:
    """Single explainable driver contributing to a risk score."""

    code: str
    label: str
    points: int
    evidence: str
    source: str  # "rule" | "model"


@dataclass(frozen=True)
class Recommendation:
    """Advisory recommendation (never auto-executes high-impact actions per ADR-007)."""

    reason: str
    evidence: str
    confidence: str
    time_window: str
    disclaimer: str = "Advisory decision support only — requires human review."


@dataclass(frozen=True)
class RiskAssessment:
    """Traceable, persisted risk evaluation for an enterprise."""

    id: str
    enterprise_id: str
    dataset_id: str
    score: int  # 0..100
    level: RiskLevel
    engine_name: str
    engine_version: str
    factors: tuple[RiskFactor, ...]
    recommendations: tuple[Recommendation, ...]
    created_by: str
    created_at: str
    metadata: dict[str, Any] = field(default_factory=dict)


__all__ = [
    "Recommendation",
    "RiskAssessment",
    "RiskFactor",
    "RiskLevel",
    "RiskThresholds",
]
