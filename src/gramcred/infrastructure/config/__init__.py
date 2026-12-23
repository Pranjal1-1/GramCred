"""GramCred configuration system.

Uses Pydantic for type-safe, validated application configuration.
Follows ADR-011.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


def _default_data_dir() -> Path:
    """Return the platform-appropriate application data directory."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "GramCred"


class DatabaseConfig(BaseModel):
    """Local SQLite database configuration."""

    filename: str = "gramcred.db"
    wal_mode: bool = True
    busy_timeout_ms: int = Field(default=5000, ge=100, le=30000)


class LoggingConfig(BaseModel):
    """Structured logging configuration."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_to_file: bool = True
    log_filename: str = "gramcred.log"
    max_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)  # 10 MB
    backup_count: int = Field(default=5, ge=1, le=50)
    json_format: bool = True


class UIConfig(BaseModel):
    """UI appearance configuration."""

    theme: Literal["light", "dark", "system"] = "system"
    font_family: str = "Segoe UI"
    sidebar_collapsed: bool = False
    window_width: int = Field(default=1400, ge=800)
    window_height: int = Field(default=900, ge=600)


class AppConfig(BaseModel):
    """Root application configuration.

    Never stores secrets. Secrets use OS secure storage.
    """

    data_dir: Path = Field(default_factory=lambda: _default_data_dir())
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    ui: UIConfig = Field(default_factory=UIConfig)
    debug: bool = False

    @property
    def db_path(self) -> Path:
        """Full path to the SQLite database file."""
        return self.data_dir / self.database.filename

    @property
    def log_path(self) -> Path:
        """Full path to the log file."""
        return self.data_dir / "logs" / self.logging.log_filename

    def ensure_directories(self) -> None:
        """Create required data directories if they don't exist."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "logs").mkdir(exist_ok=True)
        (self.data_dir / "backups").mkdir(exist_ok=True)


def load_config() -> AppConfig:
    """Load application configuration.

    Currently returns defaults. Future: load from TOML config file
    with environment overrides.
    """
    config = AppConfig()
    config.ensure_directories()
    return config
