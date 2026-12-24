"""GramCred configuration system.

Uses Pydantic for type-safe, validated application configuration.
Follows ADR-011.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

_PREFERENCES_FILENAME = "preferences.json"
_VALID_THEMES: frozenset[str] = frozenset({"light", "dark", "system"})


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


def load_theme_preference(data_dir: Path) -> Literal["light", "dark", "system"] | None:
    """Load persisted UI theme preference (non-secret JSON) if valid."""
    prefs_path = data_dir / _PREFERENCES_FILENAME
    if not prefs_path.is_file():
        return None
    try:
        raw = json.loads(prefs_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict):
        return None
    theme = raw.get("theme")
    if isinstance(theme, str) and theme in _VALID_THEMES:
        return theme  # type: ignore[return-value]
    return None


def save_theme_preference(data_dir: Path, theme: str) -> None:
    """Atomically persist UI theme preference to ``preferences.json`` (no secrets)."""
    if theme not in _VALID_THEMES:
        raise ValueError(f"Invalid theme preference: {theme!r}")
    data_dir.mkdir(parents=True, exist_ok=True)
    prefs_path = data_dir / _PREFERENCES_FILENAME
    existing: dict[str, object] = {}
    if prefs_path.is_file():
        try:
            loaded = json.loads(prefs_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, json.JSONDecodeError):
            existing = {}
    existing["theme"] = theme
    payload = json.dumps(existing, indent=2, sort_keys=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(data_dir), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, prefs_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def load_config() -> AppConfig:
    """Load application configuration with persisted UI preferences."""
    config = AppConfig()
    config.ensure_directories()
    saved_theme = load_theme_preference(config.data_dir)
    if saved_theme is not None:
        config = config.model_copy(
            update={"ui": config.ui.model_copy(update={"theme": saved_theme})}
        )
    return config
