"""Focused tests for Phase C4 — PageContainer & PageHeader standardization."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QStackedWidget

from gramcred.presentation.design_system.components import PageContainer, PageHeader
from gramcred.presentation.design_system.components.sidebar import NAV_ITEMS
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.design_system.tokens import DARK_PALETTE, LIGHT_PALETTE, SPACING
from gramcred.presentation.main_window import MainWindow
from gramcred.presentation.shell_router import PageRegistry, PageSpec

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

    from gramcred.infrastructure.config import AppConfig


def _contrast_ratio(fg: object, bg: object) -> float:
    from gramcred.presentation.design_system.tokens import Color

    assert isinstance(fg, Color)
    assert isinstance(bg, Color)

    def _lum(c: Color) -> float:
        def _chan(v: int) -> float:
            s = v / 255.0
            return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

        return 0.2126 * _chan(c.r) + 0.7152 * _chan(c.g) + 0.0722 * _chan(c.b)

    l1, l2 = _lum(fg), _lum(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


@pytest.mark.ui
class TestPageContainerC4:
    """Verify PageContainer layout contract, optional scroll, width cap, and theming."""

    def test_defaults_margins_and_spacing(self, qtbot: QtBot) -> None:
        container = PageContainer()
        qtbot.addWidget(container)

        assert not container.is_scrollable
        assert container.scroll_area is None
        m = container.content_layout.contentsMargins()
        assert (m.left(), m.top(), m.right(), m.bottom()) == (
            SPACING.xl,
            SPACING.lg,
            SPACING.xl,
            SPACING.lg,
        )
        assert container.content_layout.spacing() == SPACING.base

    def test_scrollable_option_and_custom_margins(self, qtbot: QtBot) -> None:
        container = PageContainer(scrollable=True, margins=(16, 12, 16, 20), spacing=10)
        qtbot.addWidget(container)

        assert container.is_scrollable
        assert container.scroll_area is not None
        assert container.scroll_area.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        assert container.scroll_area.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
        m = container.content_layout.contentsMargins()
        assert (m.left(), m.top(), m.right(), m.bottom()) == (16, 12, 16, 20)
        assert container.content_layout.spacing() == 10

        container.set_margins(8, 8, 8, 8)
        m2 = container.content_layout.contentsMargins()
        assert (m2.left(), m2.top(), m2.right(), m2.bottom()) == (8, 8, 8, 8)

    def test_content_insert_remove_layout_and_stretch(self, qtbot: QtBot) -> None:
        container = PageContainer()
        qtbot.addWidget(container)

        first = QLabel("First")
        second = QLabel("Second")
        inserted = QLabel("Inserted")
        row = QHBoxLayout()
        row.addWidget(QLabel("Inline"))

        container.add_widget(first)
        container.add_widget(second)
        container.insert_widget(1, inserted)
        container.add_layout(row)
        container.add_stretch()

        item0 = container.content_layout.itemAt(0)
        item1 = container.content_layout.itemAt(1)
        item2 = container.content_layout.itemAt(2)
        assert item0 is not None and item0.widget() is first
        assert item1 is not None and item1.widget() is inserted
        assert item2 is not None and item2.widget() is second

        container.remove_widget(inserted)
        next_item = container.content_layout.itemAt(1)
        assert next_item is not None and next_item.widget() is second
        assert inserted.parent() is container.content_widget  # Detached, not destroyed.

    def test_max_width_narrow_resize_and_theme(self, qtbot: QtBot) -> None:
        container = PageContainer(scrollable=True, max_width=720)
        qtbot.addWidget(container)
        container.add_widget(PageHeader("Settings", "Manage preferences", eyebrow="System"))
        container.resize(480, 600)
        container.show()

        assert container.max_width == 720
        assert container.content_widget.maximumWidth() == 720
        assert container.content_widget.width() <= 480

        container.set_max_width(None)
        assert container.max_width is None
        assert container.content_widget.maximumWidth() > 10_000

        container.apply_theme(DARK_PALETTE)
        container.apply_theme(LIGHT_PALETTE)

    def test_compatible_with_page_registry_and_existing_pages(
        self,
        qtbot: QtBot,
        test_config: AppConfig,
    ) -> None:
        # Standalone PageRegistry integration
        stack = QStackedWidget()
        qtbot.addWidget(stack)
        registry = PageRegistry(stack, initial_palette=LIGHT_PALETTE)
        page = PageContainer(scrollable=True)
        page.add_widget(PageHeader("Demo", "Reusable layout", eyebrow="Workspace"))
        idx = registry.register(
            PageSpec(key="demo", widget=page, theme_fn=page.apply_theme)
        )
        assert idx == 0
        navigated, err = registry.activate("demo")
        assert navigated
        assert err is None
        registry.apply_theme(DARK_PALETTE)

        # All 12 existing pages still register, activate, and render cleanly.
        theme = ThemeEngine(mode=ThemeMode.LIGHT)
        window = MainWindow(config=test_config, theme=theme)
        qtbot.addWidget(window)
        for item in NAV_ITEMS:
            window._navigate_to(item.key)
            assert window.current_page == item.key
            assert window._content_stack.currentWidget() is not None


@pytest.mark.ui
class TestPageHeaderC4:
    """Verify optional eyebrow, wrapping long copy, actions, a11y, and theme contrast."""

    def test_eyebrow_optional_and_toggleable(self, qtbot: QtBot) -> None:
        plain = PageHeader(title="Reports", subtitle="Snapshot history")
        qtbot.addWidget(plain)
        assert plain._eyebrow is None
        assert plain.accessibleName() == "Reports"

        plain.set_eyebrow("Intelligence")
        assert plain._eyebrow is not None
        assert plain._eyebrow.text() == "INTELLIGENCE"
        assert plain._eyebrow.isVisibleTo(plain)

        plain.set_eyebrow("")
        assert not plain._eyebrow.isVisibleTo(plain)

        with_eyebrow = PageHeader("Financials", "Append-only ledger", eyebrow="Portfolio")
        qtbot.addWidget(with_eyebrow)
        assert with_eyebrow._eyebrow is not None
        assert with_eyebrow._eyebrow.text() == "PORTFOLIO"

    def test_long_title_description_and_actions_wrap_safely(self, qtbot: QtBot) -> None:
        long_title = "Consolidated Quarterly Cash Flow and Enterprise Risk Overview"
        long_sub = (
            "Review verified minor-unit ledger totals, trend intervals, and audited "
            "enterprise assessments across the entire offline workspace without clipping."
        )
        header = PageHeader(long_title, long_sub, eyebrow="Portfolio Intelligence")
        action = QPushButton("Export PDF")
        header.add_action(action)
        qtbot.addWidget(header)
        header.resize(520, 140)
        header.show()

        assert header._title.wordWrap()
        assert header._subtitle is not None
        assert header._subtitle.wordWrap()
        assert header._actions.count() == 1
        assert header._title.width() > 0
        assert action.isVisibleTo(header)

        header.set_subtitle("")
        assert not header._subtitle.isVisibleTo(header)
        header.set_subtitle("Restored subtitle")
        assert header._subtitle.isVisibleTo(header)

        header.set_title("Renamed Page")
        assert header.accessibleName() == "Renamed Page"

    def test_eyebrow_wcag_aa_contrast_in_both_themes(self) -> None:
        light_cr = _contrast_ratio(LIGHT_PALETTE.text_tertiary, LIGHT_PALETTE.background)
        dark_cr = _contrast_ratio(DARK_PALETTE.text_tertiary, DARK_PALETTE.background)
        assert light_cr >= 4.5, f"Light eyebrow contrast {light_cr:.2f} < 4.5"
        assert dark_cr >= 4.5, f"Dark eyebrow contrast {dark_cr:.2f} < 4.5"
