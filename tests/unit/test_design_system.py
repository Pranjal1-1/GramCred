"""Tests for Stage B Calm Precision Fintech design system and shell components."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from gramcred.presentation.design_system.charts import (
    CashFlowLineChart,
    ForecastBandChart,
    IncomeExpenseBarChart,
    RiskDonutChart,
)
from gramcred.presentation.design_system.components.sidebar import Sidebar
from gramcred.presentation.design_system.components.top_bar import TopBar
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    KpiCard,
    RiskGaugeBar,
    StatusBadge,
    ToastNotification,
)
from gramcred.presentation.design_system.formatters import (
    format_bytes,
    format_compact_currency,
    format_currency,
    format_date_human,
    format_datetime_human,
    format_evidence_text,
    humanize_label,
    user_initials,
)
from gramcred.presentation.design_system.icons import build_svg_bytes, svg_icon
from gramcred.presentation.design_system.tokens import DARK_PALETTE, LIGHT_PALETTE

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot


@pytest.mark.unit
class TestFormatters:
    """Human-friendly currency, date, byte, evidence, and label formatters."""

    def test_currency_formatting(self) -> None:
        assert format_currency(125050, "INR") == "INR 1,250.50"
        assert format_currency(-650000, "INR") == "-INR 6,500.00"
        assert format_currency(50000, "INR", signed=True) == "+INR 500.00"
        assert format_compact_currency(15_000_000, "INR") == "INR 1.5L"
        assert format_compact_currency(4_500_000, "INR") == "INR 45.0k"

    def test_date_size_and_label_formatting(self) -> None:
        assert format_date_human("2026-12-24") == "24 Dec 2026"
        assert format_datetime_human("2026-12-23T11:55:49.446450Z") == "23 Dec 2026, 11:55 UTC"
        assert format_bytes(512) == "512 B"
        assert format_bytes(2048) == "2.0 KB"
        assert humanize_label("portfolio_summary") == "Portfolio Summary"
        assert user_initials("Priya Sharma") == "PS"
        assert user_initials("owner") == "OW"

    def test_evidence_rewrites_minor_units(self) -> None:
        rewritten = format_evidence_text(
            "Net cash flow is -650000 minor across 1 period(s)"
        )
        assert "-INR 6,500.00" in rewritten
        assert "minor" not in rewritten


@pytest.mark.ui
class TestDesignSystemWidgets:
    """Smoke tests for SVG icons, reusable fintech widgets, shell, and charts."""

    def test_svg_icons_render_non_empty(self, qtbot: QtBot) -> None:
        del qtbot
        raw = build_svg_bytes("dashboard", "#0B6E8C")
        assert b"<svg" in raw
        icon = svg_icon("risk", "#B91C1C", size=18)
        assert not icon.isNull()

    def test_sidebar_collapse_and_theme(self, qtbot: QtBot) -> None:
        sidebar = Sidebar()
        qtbot.addWidget(sidebar)
        assert not sidebar.is_collapsed
        sidebar.toggle_collapsed()
        assert sidebar.is_collapsed
        assert sidebar.width() == 64
        sidebar.apply_theme(DARK_PALETTE)
        sidebar.toggle_collapsed()
        assert not sidebar.is_collapsed
        assert sidebar.width() == 236

    def test_top_bar_user_and_sync_status(self, qtbot: QtBot) -> None:
        top = TopBar()
        qtbot.addWidget(top)
        top.set_context("AI Assistant")
        top.set_user("Priya Sharma", "owner")
        top.set_sync_status("Synced", is_online=True)
        top.apply_theme(DARK_PALETTE)
        assert top._context_label.text() == "AI Assistant"
        assert top._avatar.text() == "PS"
        assert top._sync_badge.text() == "Synced"

    def test_cards_badges_banners_and_toast(self, qtbot: QtBot) -> None:
        card = KpiCard("Income", "INR 1,000.00", hint="+5%", icon_name="trending_up", accent_tone="success")
        qtbot.addWidget(card)
        card.set_value("INR 2,500.00", hint="Updated")
        card.apply_theme(DARK_PALETTE)

        badge = StatusBadge("Active", tone="success")
        qtbot.addWidget(badge)
        assert badge.height() == 26
        badge.set_tone("danger", "High Risk")
        assert badge.text() == "High Risk"

        gauge = RiskGaugeBar()
        qtbot.addWidget(gauge)
        gauge.set_score(78, "high")
        gauge.apply_theme(LIGHT_PALETTE)

        banner = Banner("Advisory notice", tone="warning")
        qtbot.addWidget(banner)
        banner.apply_theme(DARK_PALETTE)

        toast = ToastNotification(card)
        toast.apply_theme(DARK_PALETTE)
        toast.show_message("Saved successfully", tone="success")
        assert toast.isVisibleTo(card)

    def test_charts_populate_and_retheme(self, qtbot: QtBot) -> None:
        bar = IncomeExpenseBarChart()
        line = CashFlowLineChart()
        band = ForecastBandChart()
        donut = RiskDonutChart()
        for w in (bar, line, band, donut):
            qtbot.addWidget(w)

        bar.set_data(["Aug", "Sep"], [4500000, 5120000], [1850000, 2230000])
        line.set_data(["Aug", "Sep"], [2650000, 2890000])
        band.set_data(
            ["Aug", "Sep", "Oct"],
            [(0, 2650000), (1, 2890000)],
            [(2, 2400000, 2770000, 3150000)],
        )
        donut.set_counts(low=3, medium=1, high=1)

        for w in (bar, line, band, donut):
            w.apply_theme(DARK_PALETTE)
            w.apply_theme(LIGHT_PALETTE)
