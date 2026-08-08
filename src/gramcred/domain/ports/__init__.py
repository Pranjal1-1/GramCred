"""Domain ports — repository and service interfaces.

Infrastructure adapters implement these interfaces.
The domain layer depends on these abstractions, never on concrete implementations.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class Repository(ABC):
    """Base repository interface for persistence operations."""

    @abstractmethod
    def health_check(self) -> bool:
        """Return True if the backing store is accessible."""
        ...
