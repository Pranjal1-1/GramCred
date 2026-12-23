"""Domain ports for external data connectors and feature dataset persistence."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from gramcred.domain.ports import Repository

if TYPE_CHECKING:
    from gramcred.domain.entities.pipeline import (
        CommodityObservation,
        CropObservation,
        FeatureDataset,
        WeatherObservation,
    )


class WeatherConnector(ABC):
    """Pluggable weather connector (e.g., public-apis candidate per ADR-012)."""

    @property
    @abstractmethod
    def source_name(self) -> str:
        ...

    @abstractmethod
    def fetch(self, location_key: str, start_date: str, end_date: str) -> list[WeatherObservation]:
        ...


class CommodityConnector(ABC):
    """Pluggable commodity/mandi price connector."""

    @property
    @abstractmethod
    def source_name(self) -> str:
        ...

    @abstractmethod
    def fetch(
        self,
        commodity: str,
        market: str,
        start_date: str,
        end_date: str,
    ) -> list[CommodityObservation]:
        ...


class CropConnector(ABC):
    """Pluggable crop observation connector."""

    @property
    @abstractmethod
    def source_name(self) -> str:
        ...

    @abstractmethod
    def fetch(self, crop: str, location_key: str, season: str) -> list[CropObservation]:
        ...


class ObservationRepository(Repository, ABC):
    """Persistence port for weather, commodity, and crop observations."""

    @abstractmethod
    def save_weather(self, items: list[WeatherObservation]) -> int:
        ...

    @abstractmethod
    def list_weather(
        self,
        location_key: str,
        start_date: str,
        end_date: str,
    ) -> list[WeatherObservation]:
        ...

    @abstractmethod
    def save_commodities(self, items: list[CommodityObservation]) -> int:
        ...

    @abstractmethod
    def list_commodities(
        self,
        commodity: str,
        start_date: str,
        end_date: str,
    ) -> list[CommodityObservation]:
        ...

    @abstractmethod
    def save_crops(self, items: list[CropObservation]) -> int:
        ...

    @abstractmethod
    def list_crops(self, location_key: str) -> list[CropObservation]:
        ...


class FeatureDatasetRepository(Repository, ABC):
    """Persistence port for versioned feature datasets."""

    @abstractmethod
    def save(self, dataset: FeatureDataset) -> None:
        ...

    @abstractmethod
    def get_by_id(self, dataset_id: str) -> FeatureDataset | None:
        ...

    @abstractmethod
    def list_for_enterprise(self, enterprise_id: str, *, limit: int = 50) -> list[FeatureDataset]:
        ...


__all__ = [
    "CommodityConnector",
    "CropConnector",
    "FeatureDatasetRepository",
    "ObservationRepository",
    "WeatherConnector",
]
