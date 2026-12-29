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

    def test_search_hook_never_overwrites_database_health(
        self,
        qtbot: QtBot,
        test_config: AppConfig,
    ) -> None:
        """SH-02: preserved search_requested hook must not clobber StatusBar DB health."""
        theme = ThemeEngine(mode=ThemeMode.LIGHT)
        window = MainWindow(config=test_config, theme=theme)
        qtbot.addWidget(window)

        window.set_database_status(True, "Database ready")
        window._top_bar.search_requested.emit()
        assert window._status_bar._db_label.text() == "Database ready"
        assert "search" not in window._status_bar._db_label.text().lower()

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
    """Smoke test for the full encrypted composition root in gramcred.app.main."""

    def test_main_bootstraps_and_shuts_down_cleanly(
        self,
        tmp_path: object,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """app.main() should onboard, open encrypted DB vault, sign in, and shut down."""
        import logging
        from pathlib import Path

        import structlog
        from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

        from gramcred import app as gramcred_app
        from gramcred.domain.entities.identity import Role
        from gramcred.infrastructure.config import AppConfig
        from gramcred.infrastructure.database.encrypted_vault import EncryptedDatabaseVault
        from gramcred.infrastructure.database.engine import get_schema_version
        from gramcred.infrastructure.database.migrations import LATEST_SCHEMA_VERSION
        from gramcred.infrastructure.security import InMemorySecretStore, KeyManager
        from gramcred.presentation.pages.auth_dialogs import LoginDialog, RecoveryKeyDialog

        assert isinstance(tmp_path, Path)
        test_cfg = AppConfig(data_dir=tmp_path / "boot_data", debug=True)
        test_cfg.ensure_directories()
        mem_store = InMemorySecretStore()

        monkeypatch.setattr("gramcred.infrastructure.config.load_config", lambda: test_cfg)
        monkeypatch.setattr(
            "gramcred.infrastructure.security.create_secret_store",
            lambda _data_dir: mem_store,
        )
        monkeypatch.setattr(RecoveryKeyDialog, "exec", lambda self: QDialog.DialogCode.Accepted)

        def _fake_login(self: LoginDialog) -> int:
            self._auth.create_user(
                username="owner",
                display_name="Owner",
                password="StrongBootPassword!",
                roles=frozenset({Role.OWNER}),
            )
            self.authenticated_context = self._auth.authenticate(
                username="owner",
                password="StrongBootPassword!",
                device_id=self._device_id,
            ).context
            return int(QDialog.DialogCode.Accepted)

        monkeypatch.setattr(LoginDialog, "exec", _fake_login)
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: None)

        try:
            exit_code = gramcred_app.main()
            assert exit_code == 0

            encrypted_db = test_cfg.data_dir / f"{test_cfg.database.filename}.enc"
            assert encrypted_db.is_file()
            assert not test_cfg.db_path.exists()  # No plaintext DB written on disk.
            assert test_cfg.log_path.is_file()

            km = KeyManager(test_cfg.data_dir / "keys", mem_store)
            vault = EncryptedDatabaseVault(encrypted_db, km)
            conn = vault.open()
            try:
                assert get_schema_version(conn) == LATEST_SCHEMA_VERSION
            finally:
                vault.close(save=False)
        finally:
            root = logging.getLogger()
            for handler in list(root.handlers):
                handler.close()
                root.removeHandler(handler)
            structlog.reset_defaults()
