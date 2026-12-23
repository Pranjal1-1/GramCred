"""UI smoke tests for ThemeEngine, design system components, and MainWindow."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.main_window import MainWindow

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

    from gramcred.infrastructure.config import AppConfig


@pytest.mark.ui
class TestThemeEngine:
    """Tests for design token stylesheet generation and runtime theme switching."""

    def test_stylesheet_uses_rgba_for_sidebar_active_bg(self) -> None:
        """Dark mode translucent sidebar active tint must preserve alpha via rgba()."""
        engine = ThemeEngine(mode=ThemeMode.DARK)
        qss = engine.generate_stylesheet()
        assert "rgba(56, 163, 204, 40)" in qss

    def test_toggle_switches_mode_and_emits_signal(self, qtbot: QtBot) -> None:
        """toggle() should switch between light and dark and emit theme_changed."""
        engine = ThemeEngine(mode=ThemeMode.LIGHT)
        assert not engine.is_dark

        with qtbot.waitSignal(engine.theme_changed, timeout=1000):
            engine.toggle()
        assert engine.is_dark

        with qtbot.waitSignal(engine.theme_changed, timeout=1000):
            engine.toggle()
        assert not engine.is_dark


@pytest.mark.ui
class TestMainWindowShell:
    """Smoke tests for the PySide6 application shell."""

    def test_main_window_initializes_on_dashboard(
        self,
        qtbot: QtBot,
        test_config: AppConfig,
    ) -> None:
        """MainWindow should start cleanly on the dashboard page."""
        theme = ThemeEngine(mode=ThemeMode.LIGHT)
        window = MainWindow(config=test_config, theme=theme)
        qtbot.addWidget(window)

        assert window.current_page == "dashboard"
        assert "GramCred" in window.windowTitle()

    def test_navigation_and_dashboard_cta(
        self,
        qtbot: QtBot,
        test_config: AppConfig,
    ) -> None:
        """Navigating pages and clicking the Dashboard CTA should switch views."""
        theme = ThemeEngine(mode=ThemeMode.LIGHT)
        window = MainWindow(config=test_config, theme=theme)
        qtbot.addWidget(window)

        window._dashboard_page.add_enterprise_requested.emit()
        assert window.current_page == "enterprises"
        assert window._top_bar._context_label.text() == "Enterprises"

        window._navigate_to("financials")
        assert window.current_page == "financials"

    def test_search_placeholder_updates_status_bar(
        self,
        qtbot: QtBot,
        test_config: AppConfig,
    ) -> None:
        """Triggering search should provide non-silent status bar feedback."""
        theme = ThemeEngine(mode=ThemeMode.LIGHT)
        window = MainWindow(config=test_config, theme=theme)
        qtbot.addWidget(window)

        window._top_bar.search_requested.emit()
        assert "search" in window._status_bar._db_label.text().lower()

    def test_page_header_set_subtitle_creates_missing_label(self, qtbot: QtBot) -> None:
        """PageHeader.set_subtitle should create a subtitle label when initially omitted."""
        header = PageHeader(title="Reports")
        qtbot.addWidget(header)
        assert header._subtitle is None

        header.set_subtitle("Snapshot history")
        assert header._subtitle is not None
        assert header._subtitle.text() == "Snapshot history"


@pytest.mark.ui
class TestAppBootstrap:
    """Smoke test for the full composition root in gramcred.app.main."""

    def test_main_bootstraps_and_shuts_down_cleanly(
        self,
        tmp_path: object,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """app.main() should wire config, logging, DB, theme, and window without error."""
        import logging
        from pathlib import Path

        import structlog
        from PySide6.QtWidgets import QApplication, QMessageBox

        from gramcred import app as gramcred_app
        from gramcred.infrastructure.config import AppConfig
        from gramcred.infrastructure.database.engine import (
            SCHEMA_VERSION,
            close_engine,
            create_engine,
            get_schema_version,
        )

        assert isinstance(tmp_path, Path)
        test_cfg = AppConfig(data_dir=tmp_path / "boot_data", debug=True)
        test_cfg.ensure_directories()

        monkeypatch.setattr("gramcred.infrastructure.config.load_config", lambda: test_cfg)
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: None)

        try:
            exit_code = gramcred_app.main()
            assert exit_code == 0
            assert test_cfg.db_path.is_file()
            assert test_cfg.log_path.is_file()

            conn = create_engine(test_cfg.db_path)
            try:
                assert get_schema_version(conn) == SCHEMA_VERSION
            finally:
                close_engine(conn)
        finally:
            root = logging.getLogger()
            for handler in list(root.handlers):
                handler.close()
                root.removeHandler(handler)
            structlog.reset_defaults()
