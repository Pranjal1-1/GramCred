"""Tests for structured logging setup."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

import structlog

from gramcred.infrastructure.config import AppConfig, LoggingConfig
from gramcred.infrastructure.logging import get_logger, setup_logging

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _cleanup_handlers() -> None:
    """Close and remove root logging handlers so temp files can be cleaned up."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        handler.close()
        root.removeHandler(handler)


class TestLoggingSetup:
    """Tests for setup_logging and get_logger."""

    def test_setup_logging_creates_json_log_file(self, tmp_path: Path) -> None:
        """When json_format=True, file logs should be valid JSON lines."""
        config = AppConfig(
            data_dir=tmp_path / "app",
            logging=LoggingConfig(level="INFO", log_to_file=True, json_format=True),
        )
        try:
            logger = setup_logging(config)
            logger.info("test.event", value=42)

            for handler in logging.getLogger().handlers:
                handler.flush()

            assert config.log_path.is_file()
            lines = config.log_path.read_text(encoding="utf-8").strip().splitlines()
            assert len(lines) >= 1
            payload = json.loads(lines[-1])
            assert payload["event"] == "test.event"
            assert payload["value"] == 42
            assert payload["level"] == "info"
        finally:
            _cleanup_handlers()
            structlog.reset_defaults()

    def test_setup_logging_respects_plain_file_format(self, tmp_path: Path) -> None:
        """When json_format=False, file logs should use plain console format."""
        config = AppConfig(
            data_dir=tmp_path / "app",
            logging=LoggingConfig(level="INFO", log_to_file=True, json_format=False),
        )
        try:
            logger = setup_logging(config)
            logger.info("test.plain")

            for handler in logging.getLogger().handlers:
                handler.flush()

            content = config.log_path.read_text(encoding="utf-8").strip()
            assert "test.plain" in content
            assert not content.startswith("{")
        finally:
            _cleanup_handlers()
            structlog.reset_defaults()

    def test_setup_logging_is_idempotent(self, tmp_path: Path) -> None:
        """Calling setup_logging twice should not duplicate handlers."""
        config = AppConfig(
            data_dir=tmp_path / "app",
            logging=LoggingConfig(log_to_file=True),
        )
        try:
            setup_logging(config)
            first_count = len(logging.getLogger().handlers)
            setup_logging(config)
            second_count = len(logging.getLogger().handlers)
            assert first_count == second_count == 2
        finally:
            _cleanup_handlers()
            structlog.reset_defaults()

    def test_get_logger_returns_bound_logger(self) -> None:
        """get_logger should return a logger usable for structured events."""
        logger = get_logger("gramcred.test")
        assert logger is not None

    def test_setup_logging_handles_none_stderr_in_windowed_exe(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Windowed PyInstaller builds set sys.stderr=None; logging must not crash."""
        import sys

        monkeypatch.setattr(sys, "stderr", None)
        config = AppConfig(
            data_dir=tmp_path / "windowed",
            logging=LoggingConfig(level="INFO", log_to_file=True, json_format=True),
        )
        try:
            logger = setup_logging(config)
            logger.info("windowed.boot_ok")
            for handler in logging.getLogger().handlers:
                handler.flush()
            text = config.log_path.read_text(encoding="utf-8")
            assert "windowed.boot_ok" in text
        finally:
            _cleanup_handlers()
            structlog.reset_defaults()
