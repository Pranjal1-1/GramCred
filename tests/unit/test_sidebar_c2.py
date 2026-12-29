"""Focused tests for Phase C2 — Premium Sidebar & Navigation."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest

from gramcred import __version__
from gramcred.presentation.design_system.components.sidebar import (
    NAV_ITEMS,
    NAV_SHORTCUTS,
    Sidebar,
    get_nav_shortcut,
)
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.design_system.tokens import CONTROLS, DARK_PALETTE, LIGHT_PALETTE
from gramcred.presentation.main_window import MainWindow

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

    from gramcred.infrastructure.config import AppConfig


@pytest.mark.ui
class TestSidebarNavigationC2:
    """Verify visual order, SH-01 shortcuts, collapse stability, a11y, and keyboard nav."""

    def test_all_twelve_items_and_visual_order(self, qtbot: QtBot) -> None:
        sidebar = Sidebar()
        qtbot.addWidget(sidebar)

        expected_keys = [
            "dashboard",
            "enterprises",
            "financials",
            "documents",
            "forecasting",
            "risk",
            "analytics",
            "reports",
            "ai",
            "knowledge",
            "admin",
            "settings",
        ]
        assert len(NAV_ITEMS) == 12
        assert sidebar._ordered_keys == expected_keys
        assert list(sidebar._buttons.keys()) == expected_keys

    def test_shortcuts_match_visual_order_sh01(self, qtbot: QtBot) -> None:
        del qtbot
        expected = {
            "dashboard": "Ctrl+1",
            "enterprises": "Ctrl+2",
            "financials": "Ctrl+3",
            "documents": "Ctrl+4",
            "forecasting": "Ctrl+5",
            "risk": "Ctrl+6",
            "analytics": "Ctrl+7",
            "reports": "Ctrl+8",
            "ai": "Ctrl+9",
        }
        assert expected == NAV_SHORTCUTS
        assert get_nav_shortcut("documents") == "Ctrl+4"
        assert get_nav_shortcut("ai") == "Ctrl+9"
        assert get_nav_shortcut("admin") is None
        assert get_nav_shortcut("knowledge") is None
        assert get_nav_shortcut("settings") is None

    def test_mainwindow_actions_match_nav_shortcuts_without_conflicts(
        self,
        qtbot: QtBot,
        test_config: AppConfig,
    ) -> None:
        theme = ThemeEngine(mode=ThemeMode.LIGHT)
        window = MainWindow(config=test_config, theme=theme)
        qtbot.addWidget(window)

        action_map = {
            a.shortcut().toString(QKeySequence.SequenceFormat.PortableText): a
            for a in window.actions()
            if not a.shortcut().isEmpty()
        }
        # All shell shortcuts must be unique (no silent collision).
        non_empty = [
            a.shortcut().toString(QKeySequence.SequenceFormat.PortableText)
            for a in window.actions()
            if not a.shortcut().isEmpty()
        ]
        assert len(non_empty) == len(set(non_empty))

        for key, shortcut in NAV_SHORTCUTS.items():
            assert shortcut in action_map
            action_map[shortcut].trigger()
            assert window.current_page == key

        # Confirm Administration is NOT bound to Ctrl+9.
        assert window.current_page == "ai"

    def test_tooltips_and_a11y_persist_when_collapsed(self, qtbot: QtBot) -> None:
        sidebar = Sidebar()
        qtbot.addWidget(sidebar)

        for item in NAV_ITEMS:
            btn = sidebar._buttons[item.key]
            shortcut = get_nav_shortcut(item.key)
            expected_tip = f"{item.label} ({shortcut})" if shortcut else item.label
            assert btn.toolTip() == expected_tip
            assert btn.accessibleName() == item.label
            assert item.label in btn.accessibleDescription()

        assert sidebar._collapse_btn.accessibleName() == "Collapse sidebar"
        sidebar.set_collapsed(True)
        assert sidebar._collapse_btn.accessibleName() == "Expand sidebar"
        assert "Expand" in sidebar._collapse_btn.toolTip()

        for item in NAV_ITEMS:
            btn = sidebar._buttons[item.key]
            shortcut = get_nav_shortcut(item.key)
            expected_tip = f"{item.label} ({shortcut})" if shortcut else item.label
            assert btn.text() == ""
            assert btn.toolTip() == expected_tip
            assert btn.accessibleName() == item.label

    def test_repeated_collapse_never_reparents_collapse_btn(self, qtbot: QtBot) -> None:
        sidebar = Sidebar()
        qtbot.addWidget(sidebar)
        sidebar.show()

        initial_parent = sidebar._collapse_btn.parent()
        for cycle in range(5):
            sidebar.toggle_collapsed()
            assert sidebar.is_collapsed
            assert sidebar.width() == CONTROLS.sidebar_collapsed_width
            assert sidebar._collapse_btn.parent() is initial_parent
            assert all(not lbl.isVisibleTo(sidebar) for lbl in sidebar._section_labels)
            assert all(div.isVisibleTo(sidebar) for div in sidebar._section_dividers)

            sidebar.toggle_collapsed()
            assert not sidebar.is_collapsed
            assert sidebar.width() == CONTROLS.sidebar_width
            assert sidebar._collapse_btn.parent() is initial_parent
            assert all(lbl.isVisibleTo(sidebar) for lbl in sidebar._section_labels)
            assert all(not div.isVisibleTo(sidebar) for div in sidebar._section_dividers)
            assert cycle >= 0

    def test_keyboard_arrow_navigation_and_activation(self, qtbot: QtBot) -> None:
        sidebar = Sidebar()
        qtbot.addWidget(sidebar)
        sidebar.show()

        emitted: list[str] = []
        sidebar.navigation_requested.connect(emitted.append)

        first = sidebar._buttons["dashboard"]
        first.setFocus()
        sidebar.activateWindow()
        QTest.keyClick(first, Qt.Key.Key_Down)
        assert sidebar.focusWidget() is sidebar._buttons["enterprises"]

        QTest.keyClick(sidebar._buttons["enterprises"], Qt.Key.Key_Up)
        assert sidebar.focusWidget() is sidebar._buttons["dashboard"]

        # Wrap around from first -> last.
        QTest.keyClick(first, Qt.Key.Key_Up)
        assert sidebar.focusWidget() is sidebar._buttons["settings"]

        # Home / End jump cleanly.
        QTest.keyClick(sidebar._buttons["settings"], Qt.Key.Key_Home)
        assert sidebar.focusWidget() is sidebar._buttons["dashboard"]
        QTest.keyClick(sidebar._buttons["dashboard"], Qt.Key.Key_End)
        assert sidebar.focusWidget() is sidebar._buttons["settings"]

        # Enter activates the focused button.
        QTest.keyClick(sidebar._buttons["settings"], Qt.Key.Key_Return)
        assert emitted == ["settings"]
        assert sidebar._buttons["settings"].active
        assert "current page" in sidebar._buttons["settings"].accessibleDescription()

    def test_footer_simplified_without_duplicating_status_bar(self, qtbot: QtBot) -> None:
        sidebar = Sidebar()
        qtbot.addWidget(sidebar)

        assert sidebar._footer_text.text() == f"v{__version__}"
        assert "AES-256 Encrypted" not in sidebar._footer_text.text()
        assert "AES-256-GCM" in sidebar._lock_icon.toolTip()

    def test_theme_switching_preserves_state_and_icons(self, qtbot: QtBot) -> None:
        sidebar = Sidebar()
        qtbot.addWidget(sidebar)
        sidebar.set_active("analytics")
        sidebar.set_collapsed(True)

        sidebar.apply_theme(DARK_PALETTE)
        assert sidebar._buttons["analytics"].active
        assert sidebar.is_collapsed
        assert not sidebar._buttons["analytics"].icon().isNull()

        sidebar.apply_theme(LIGHT_PALETTE)
        assert sidebar._buttons["analytics"].active
        assert sidebar.is_collapsed
        assert not sidebar._buttons["analytics"].icon().isNull()

    def test_sidebar_navigation_integrates_with_lazy_page_registry(
        self,
        qtbot: QtBot,
        test_config: AppConfig,
    ) -> None:
        theme = ThemeEngine(mode=ThemeMode.LIGHT)
        window = MainWindow(config=test_config, theme=theme)
        qtbot.addWidget(window)

        for item in NAV_ITEMS:
            window._sidebar._buttons[item.key].click()
            assert window.current_page == item.key
            assert window._sidebar._buttons[item.key].active
            assert window._top_bar._context_label.text() == item.label
