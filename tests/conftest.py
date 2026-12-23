"""Shared test fixtures for GramCred test suite."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Iterator
    from pathlib import Path

    from gramcred.infrastructure.config import AppConfig


@pytest.fixture
def tmp_data_dir(tmp_path: Path) -> Path:
    """Provide a temporary data directory for tests."""
    data = tmp_path / "gramcred_test"
    data.mkdir()
    (data / "logs").mkdir()
    (data / "backups").mkdir()
    return data


@pytest.fixture
def tmp_db_path(tmp_data_dir: Path) -> Path:
    """Provide a temporary database path."""
    return tmp_data_dir / "test.db"


@pytest.fixture
def test_config(tmp_data_dir: Path) -> AppConfig:
    """Provide a test AppConfig pointing at temp directories."""
    from gramcred.infrastructure.config import AppConfig

    return AppConfig(data_dir=tmp_data_dir, debug=True)


@pytest.fixture
def db_connection(tmp_db_path: Path) -> Iterator[sqlite3.Connection]:
    """Provide a fresh SQLite connection for testing."""
    from gramcred.infrastructure.database.engine import create_engine

    conn = create_engine(tmp_db_path)
    yield conn
    conn.close()
