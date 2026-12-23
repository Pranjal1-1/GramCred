"""Domain ports for pluggable risk classifiers and risk assessment storage."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from gramcred.domain.ports import Repository

if TYPE_CHECKING:
    from gramcred.domain.entities.pipeline import FeatureDataset
    from gramcred.domain.entities.risk import RiskAssessment, RiskFactor


class RiskClassifier(ABC):
    """Pluggable ML risk model interface (Logistic Regression, Random Forest, etc.)."""

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    @abstractmethod
    def version(self) -> str:
        ...

    @abstractmethod
    def score(self, dataset: FeatureDataset) -> tuple[int, list[RiskFactor]]:
        """Return ``(score_0_to_100, explanatory_factors)``."""
        ...


class RiskAssessmentRepository(Repository, ABC):
    """Persistence port for traceable risk assessments."""

    @abstractmethod
    def save(self, assessment: RiskAssessment) -> None:
        ...

    @abstractmethod
    def list_for_enterprise(self, enterprise_id: str, *, limit: int = 50) -> list[RiskAssessment]:
        ...


__all__ = ["RiskAssessmentRepository", "RiskClassifier"]
