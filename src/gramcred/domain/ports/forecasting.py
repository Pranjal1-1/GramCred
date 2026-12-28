"""Domain ports for pluggable forecasting models and forecast persistence."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from gramcred.domain.ports import Repository

if TYPE_CHECKING:
    from gramcred.domain.entities.forecasting import ForecastPoint, ForecastRun, ForecastRunMeta


class ForecastModel(ABC):
    """Pluggable forecasting model interface (Prophet, SARIMA, baseline, etc.)."""

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    @abstractmethod
    def version(self) -> str:
        ...

    @abstractmethod
    def forecast(
        self,
        series: list[tuple[str, int]],
        *,
        horizon_months: int,
    ) -> list[ForecastPoint]:
        """Produce ``horizon_months`` future forecast points from ``(YYYY-MM, value_minor)``."""
        ...


class ForecastRepository(Repository, ABC):
    """Persistence port for forecast runs and generated horizon points."""

    @abstractmethod
    def save_run(self, run: ForecastRun) -> None:
        ...

    @abstractmethod
    def get_run(self, run_id: str) -> ForecastRun | None:
        ...

    @abstractmethod
    def list_runs(self, enterprise_id: str, *, limit: int = 50) -> list[ForecastRun]:
        ...

    @abstractmethod
    def get_latest_meta_for_enterprises(
        self,
        enterprise_ids: list[str],
    ) -> dict[str, ForecastRunMeta]:
        """Return lightweight latest forecast metadata per enterprise ID."""
        ...


__all__ = ["ForecastModel", "ForecastRepository"]
