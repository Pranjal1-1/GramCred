"""Focused tests for Phase C3 — Premium TopBar & StatusBar."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QPushButton

from gramcred.presentation.design_system.components.status_bar import StatusBar
from gramcred.presentation.design_system.components.top_bar import TopBar
from gramcred.presentation.design_system.event_bus import AppEventBus, VaultStateChanged
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.design_system.tokens import DARK_PALETTE, LIGHT_PALETTE
from gramcred.presentation.main_window import MainWindow

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

    from gramcred.infrastructure.config import AppConfig


@pytest.mark.ui
class TestTopBarC3:
    """Verify SH-02 search removal/hook, interactive native QMenu, and accessibility."""

    def test_no_visible_search_trigger_and_hook_preserved(self, qtbot: QtBot) -> None:
        top = TopBar()
        qtbot.addWidget(top)
        top.show()

        for btn in top.findChildren(QPushButton):
            assert "search" not in btn.text().lower()
            assert "ctrl+k" not in btn.toolTip().lower()
        assert not hasattr(top, "_search_btn")

        fired: list[bool] = []
        top.search_requested.connect(lambda: fired.append(True))
        top.search_requested.emit()
        assert fired == [True]

    def test_user_menu_actions_and_no_fake_lock(self, qtbot: QtBot) -> None:
        top = TopBar()
        qtbot.addWidget(top)
        top.set_user("Priya Sharma", "owner")

        enabled_texts = [a.text() for a in top.user_menu.actions() if a.isEnabled() and not a.isSeparator()]
        assert enabled_texts == ["&Settings", "&About GramCred", "E&xit GramCred"]
        assert all("lock" not in t.lower() for t in enabled_texts)

        # Disabled identity header reflects actual user display info.
        header = top.user_menu.actions()[0]
        assert not header.isEnabled()
        assert "Priya Sharma" in header.text()
        assert "Owner" in header.text()

        events: list[str] = []
        top.settings_requested.connect(lambda: events.append("settings"))
        top.about_requested.connect(lambda: events.append("about"))
        top.exit_requested.connect(lambda: events.append("exit"))

        top._settings_action.trigger()
        top._about_action.trigger()
        top._exit_action.trigger()
        assert events == ["settings", "about", "exit"]

    def test_settings_about_and_safe_exit_integration(
        self,
        qtbot: QtBot,
        test_config: AppConfig,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        theme = ThemeEngine(mode=ThemeMode.LIGHT)
        window = MainWindow(config=test_config, theme=theme)
        qtbot.addWidget(window)

        # Settings navigation
        window._top_bar._settings_action.trigger()
        assert window.current_page == "settings"
        assert window._top_bar._context_label.text() == "Settings"

        # About dialog (no secrets, zero crashes)
        about_calls: list[tuple[str, str]] = []
        monkeypatch.setattr(
            QMessageBox,
            "about",
            lambda _parent, title, text: about_calls.append((title, text)),
        )
        window._top_bar._about_action.trigger()
        assert len(about_calls) == 1
        assert "GramCred" in about_calls[0][0]
        assert "AES-256-GCM" in about_calls[0][1]

        # Exit uses the safe closeEvent vault-flush callback.
        flushed: list[bool] = []

        def _flush() -> bool:
            flushed.append(True)
            return True

        window.set_vault_flush_callback(_flush)
        window._top_bar._exit_action.trigger()
        assert flushed == [True]

    def test_search_shortcut_removed_and_hook_does_not_clobber_status(
        self,
        qtbot: QtBot,
        test_config: AppConfig,
    ) -> None:
        theme = ThemeEngine(mode=ThemeMode.LIGHT)
        window = MainWindow(config=test_config, theme=theme)
        qtbot.addWidget(window)

        shortcuts = [a.shortcut().toString() for a in window.actions() if not a.shortcut().isEmpty()]
        assert "Ctrl+K" not in shortcuts

        window.set_database_status(False, "Database integrity warning")
        window.notify_vault_save_status(True, "AES-256-GCM vault opened")
        window._top_bar.search_requested.emit()

        assert window._status_bar._db_label.text() == "Database integrity warning"
        assert window._status_bar._enc_label.text() == "Encrypted vault active"
        assert window._status_bar._transient_label.text() == ""

    def test_topbar_a11y_keyboard_focus_and_theme_switching(self, qtbot: QtBot) -> None:
        top = TopBar()
        qtbot.addWidget(top)
        top.set_user("Ananya Rao", "analyst")

        assert top._theme_btn.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert top._user_btn.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert "dark" in top._theme_btn.accessibleName().lower()
        assert "Ananya Rao" in top._user_btn.accessibleName()
        assert top.user_menu.accessibleName() == "Account menu"

        top.set_theme_icon(True)
        assert "light" in top._theme_btn.accessibleName().lower()
        top.apply_theme(DARK_PALETTE)
        # Native Qt popup menus must not attach QGraphicsDropShadowEffect on Windows
        # (breaks backing-store compositing and ghosts menu text behind sibling widgets).
        assert top.user_menu.graphicsEffect() is None
        top.apply_theme(LIGHT_PALETTE)
        assert top.user_menu.graphicsEffect() is None


@pytest.mark.ui
class TestStatusBarC3:
    """Verify honest unknown/error states, DB vs vault independence, transient area, and cleanup."""

    def test_initial_unknown_states_are_honest(self, qtbot: QtBot) -> None:
        bar = StatusBar()
        qtbot.addWidget(bar)

        assert bar._db_label.text() == "Database status unavailable"
        assert bar._enc_label.text() == "Vault status unavailable"
        assert "encrypted vault active" not in bar._enc_label.text().lower()

    def test_vault_events_update_independently_of_db_health(self, qtbot: QtBot) -> None:
        bus = AppEventBus()
        bar = StatusBar()
        qtbot.addWidget(bar)
        bar.bind_event_bus(bus)

        bar.set_database_status(False, "Database integrity warning")
        bus.publish(VaultStateChanged(ok=True, message="Database ready"))
        assert bar._db_label.text() == "Database integrity warning"
        assert bar._db_label.property("tone") == "danger"
        assert bar._enc_label.text() == "Encrypted vault active"
        assert bar._enc_label.property("tone") == "normal"

        # Long vault error truncates cleanly while preserving full tooltip.
        long_err = "Vault save failed - disk full on encrypted volume / target directory unavailable"
        bus.publish(VaultStateChanged(ok=False, message=long_err))
        assert bar._enc_label.property("tone") == "danger"
        assert len(bar._enc_label.text()) <= 44
        assert bar._enc_label.text().endswith("\u2026")
        assert long_err in bar._enc_label.toolTip()
        assert bar._db_label.text() == "Database integrity warning"

        # Recovering DB status does not silently erase vault error.
        bar.set_database_status(True)
        assert bar._db_label.text() == "Database ready"
        assert bar._enc_label.property("tone") == "danger"

        # Returning vault to unknown state works honestly.
        bar.set_vault_status(None)
        assert bar._enc_label.text() == "Vault status unavailable"
        assert bar._enc_label.property("tone") == "normal"

    def test_transient_messages_independent_repeated_and_elided(self, qtbot: QtBot) -> None:
        bar = StatusBar()
        qtbot.addWidget(bar)
        bar.resize(760, 28)
        bar.show()

        bar.set_database_status(True, "Database ready")
        bar.set_vault_status(True, "AES-256-GCM vault opened")

        long_msg = "Export completed successfully for all enterprises in the portfolio summary report"
        bar.set_message(long_msg, duration_ms=10_000)
        assert bar._db_label.text() == "Database ready"
        assert bar._enc_label.text() == "Encrypted vault active"
        assert bar._transient_label.toolTip() == long_msg
        assert bar._transient_label.text() != ""

        bar.set_message("Second message", duration_ms=10_000)
        assert bar._transient_label.toolTip() == "Second message"

        bar.clear_message()
        assert bar._transient_label.text() == ""
        assert bar._db_label.text() == "Database ready"
        assert bar._enc_label.text() == "Encrypted vault active"

    def test_theme_switching_and_subscription_cleanup(self, qtbot: QtBot) -> None:
        bus = AppEventBus()
        bar = StatusBar()
        qtbot.addWidget(bar)
        bar.bind_event_bus(bus)
        assert bus.subscription_count == 1

        bar.set_database_status(True, "Database ready")
        bus.publish(VaultStateChanged(ok=False, message="Permission denied"))
        bar.apply_theme(DARK_PALETTE)
        assert bar._enc_label.property("tone") == "danger"
        assert bar._db_label.text() == "Database ready"

        bar.apply_theme(LIGHT_PALETTE)
        assert bar._enc_label.property("tone") == "danger"

        # Repeated bind does not duplicate subscriptions.
        bar.bind_event_bus(bus)
        assert bus.subscription_count == 1

        bar.unbind_event_bus()
        assert bus.subscription_count == 0
        bus.publish(VaultStateChanged(ok=True, message="Ignored after unbind"))
        assert bar._enc_label.property("tone") == "danger"

    def test_owner_destruction_auto_cleans_subscription(self, qtbot: QtBot) -> None:
        del qtbot
        from PySide6.QtCore import QCoreApplication, QEvent

        bus = AppEventBus()
        bar = StatusBar()
        bar.bind_event_bus(bus)
        assert bus.subscription_count == 1

        bar.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QCoreApplication.processEvents()
        assert bus.subscription_count == 0
