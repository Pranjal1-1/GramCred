"""Tests for the configuration system."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from pydantic import ValidationError

from gramcred.infrastructure.config import (
    AppConfig,
    DatabaseConfig,
    LoggingConfig,
    UIConfig,
    load_config,
)

if TYPE_CHECKING:
    from pathlib import Path


class TestAppConfig:
    """Tests for the AppConfig model."""

    def test_defaults_are_valid(self) -> None:
        """Default configuration should be valid Pydantic model."""
        config = AppConfig()
        assert config.database.wal_mode is True
        assert config.logging.level == "INFO"
        assert config.ui.theme == "system"
        assert config.debug is False

    def test_custom_data_dir(self, tmp_path: Path) -> None:
        """Custom data directory should be respected."""
        config = AppConfig(data_dir=tmp_path / "custom")
        assert config.data_dir == tmp_path / "custom"

    def test_db_path_is_inside_data_dir(self, tmp_path: Path) -> None:
        """Database path should be derived from data_dir."""
        config = AppConfig(data_dir=tmp_path)
        assert config.db_path == tmp_path / "gramcred.db"

    def test_log_path_is_inside_data_dir(self, tmp_path: Path) -> None:
        """Log path should be inside data_dir/logs."""
        config = AppConfig(data_dir=tmp_path)
        assert config.log_path == tmp_path / "logs" / "gramcred.log"

    def test_ensure_directories_creates_structure(self, tmp_path: Path) -> None:
        """ensure_directories should create data_dir, logs, backups."""
        data = tmp_path / "new_dir"
        config = AppConfig(data_dir=data)
        config.ensure_directories()
        assert data.is_dir()
        assert (data / "logs").is_dir()
        assert (data / "backups").is_dir()

    def test_busy_timeout_validation(self) -> None:
        """Busy timeout must be within bounds."""
        with pytest.raises(ValidationError):
            DatabaseConfig(busy_timeout_ms=50)  # Below minimum of 100

    def test_invalid_log_level_rejected(self) -> None:
        """Invalid log levels should be rejected."""
        with pytest.raises(ValidationError):
            LoggingConfig(level="VERBOSE")  # type: ignore[arg-type]

    def test_load_config_creates_directories(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """load_config should create directories and return valid config."""
        # Monkey-patch the default data dir
        monkeypatch.setattr(
            "gramcred.infrastructure.config._default_data_dir",
            lambda: tmp_path / "test_app_data",
        )
        config = load_config()
        assert config.data_dir.is_dir()


class TestDatabaseConfig:
    """Tests for database configuration defaults."""

    def test_defaults(self) -> None:
        config = DatabaseConfig()
        assert config.filename == "gramcred.db"
        assert config.wal_mode is True
        assert config.busy_timeout_ms == 5000


class TestUIConfig:
    """Tests for UI configuration."""

    def test_defaults(self) -> None:
        config = UIConfig()
        assert config.theme == "system"
        assert config.font_family == "Segoe UI"
        assert config.window_width >= 800
        assert config.window_height >= 600
