"""Focused unit and widget tests for Phase D2 shared components and QtCharts."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
from PySide6.QtCharts import QCategoryAxis, QChart
from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QFont

from gramcred.domain.entities.risk import RiskLevel
from gramcred.presentation.design_system.charts import (
    CashFlowLineChart,
    ForecastBandChart,
    IncomeExpenseBarChart,
    RiskDonutChart,
)
from gramcred.presentation.design_system.components import (
    DateRangePicker,
    FinancialValue,
    KpiCard,
    RiskBadge,
    RiskGaugeBar,
)
from gramcred.presentation.design_system.components.date_range_picker import preset_bounds
from gramcred.presentation.design_system.tokens import DARK_PALETTE, LIGHT_PALETTE, Color

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot


def _contrast_ratio(fg: Color, bg: Color) -> float:
    def _lum(c: Color) -> float:
        def _chan(v: int) -> float:
            s = v / 255.0
            return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

        return 0.2126 * _chan(c.r) + 0.7152 * _chan(c.g) + 0.0722 * _chan(c.b)

    l1, l2 = _lum(fg), _lum(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


@pytest.mark.ui
class TestFinancialValue:
    """Exact minor-unit formatting, signs, compact mode, tnum, theme, and a11y."""

    def test_positive_negative_zero_unavailable(self, qtbot: QtBot) -> None:
        fv = FinancialValue(1_250_50, "INR", signed=True, semantic=True)
        qtbot.addWidget(fv)
        assert fv.text() == "+INR 1,250.50"
        assert fv.tone == "success"
        assert "Positive" in fv.accessibleName()
        assert "+INR 1,250.50" in fv.accessibleDescription()

        fv.set_value(-650_000, semantic=True)
        assert fv.text() == "-INR 6,500.00"
        assert fv.tone == "danger"
        assert "Negative" in fv.accessibleName()

        fv.set_value(0, semantic=True)
        assert fv.text() == "INR 0.00"
        assert fv.tone == "neutral"
        assert "Zero" in fv.accessibleName()

        fv.set_value(None, unavailable_text="Restricted")
        assert fv.text() == "Restricted"
        assert fv.tone == "muted"
        assert "Restricted" in fv.accessibleName()

    def test_compact_mode_preserves_exact_tooltip_and_tnum(self, qtbot: QtBot) -> None:
        fv = FinancialValue(15_234_567, "INR", compact=True, signed=True, semantic=True)
        qtbot.addWidget(fv)
        assert fv.text() == "+INR 1.5L"
        assert fv.toolTip() == "+INR 152,345.67"
        assert "+INR 152,345.67" in fv.accessibleDescription()

        # Verify tabular numeral OpenType tag is enabled on font.
        tag = QFont.Tag.fromString("tnum")
        assert fv.font().isFeatureSet(tag)

        fv.apply_theme(DARK_PALETTE)
        fv.apply_theme(LIGHT_PALETTE)

    def test_rejects_float_and_bool(self, qtbot: QtBot) -> None:
        del qtbot
        with pytest.raises(TypeError, match="exact int minor-unit"):
            FinancialValue(12.34)  # type: ignore[arg-type]
        with pytest.raises(TypeError, match="exact int minor-unit"):
            FinancialValue(True)  # type: ignore[arg-type]


@pytest.mark.ui
class TestRiskBadge:
    """Domain severity mapping, grayscale-distinct icons, a11y, and WCAG contrast."""

    def test_all_supported_levels_and_distinct_icons(self, qtbot: QtBot) -> None:
        seen_icons: set[str] = set()
        for lvl, expected_label in (
            (RiskLevel.LOW, "Low"),
            (RiskLevel.MEDIUM, "Medium"),
            (RiskLevel.HIGH, "High"),
        ):
            badge = RiskBadge(lvl, score=42, show_suffix=True)
            qtbot.addWidget(badge)
            assert expected_label in badge.text
            assert "42" in badge.text
            assert "42 out of 100" in badge.accessibleName()
            assert badge.icon_name not in seen_icons
            seen_icons.add(badge.icon_name)
            badge.apply_theme(DARK_PALETTE)
            badge.apply_theme(LIGHT_PALETTE)

        unassessed = RiskBadge(None)
        qtbot.addWidget(unassessed)
        assert unassessed.text == "Unassessed"
        assert unassessed.icon_name == "info"

        unavailable = RiskBadge("unavailable")
        qtbot.addWidget(unavailable)
        assert unavailable.text == "Unavailable"

    def test_rejects_unknown_severity(self, qtbot: QtBot) -> None:
        del qtbot
        with pytest.raises(ValueError, match="Unsupported risk severity"):
            RiskBadge("critical")

    def test_wcag_aa_contrast_light_and_dark(self) -> None:
        for pal in (LIGHT_PALETTE, DARK_PALETTE):
            for fg, bg in (
                (pal.success, pal.success_subtle),
                (pal.warning, pal.warning_subtle),
                (pal.danger, pal.danger_subtle),
                (pal.text_secondary, pal.surface_sunken),
            ):
                ratio = _contrast_ratio(fg, bg)
                assert ratio >= 4.5, f"RiskBadge contrast {ratio:.2f} < 4.5"


@pytest.mark.ui
class TestDateRangePicker:
    """Native QDateEdit controls, presets, validation, reset, and keyboard focus."""

    def test_preset_bounds_helper(self) -> None:
        ref = date(2026, 12, 28)
        assert preset_bounds("all", today=ref) == (None, None)
        assert preset_bounds("30", today=ref) == (date(2026, 11, 28), ref)
        assert preset_bounds("ytd", today=ref) == (date(2026, 1, 1), ref)

    def test_presets_custom_validation_and_reset(self, qtbot: QtBot) -> None:
        picker = DateRangePicker()
        qtbot.addWidget(picker)
        picker.show()

        emitted: list[tuple[object, object]] = []
        picker.range_changed.connect(lambda a, b: emitted.append((a, b)))

        assert picker._start_edit.calendarPopup()
        assert picker._end_edit.calendarPopup()
        assert not picker._start_edit.isVisibleTo(picker)

        picker.set_preset("30")
        assert picker.from_date is not None
        assert picker.to_date is not None
        assert len(emitted) == 1

        # Invalid range (start > end) must block emit and surface inline error.
        ok = picker.set_range("2026-12-20", "2026-12-01")
        assert not ok
        assert not picker.is_valid
        assert picker._error_label.isVisibleTo(picker)
        assert len(emitted) == 1

        # Valid custom range emits exact ISO strings.
        ok2 = picker.set_range("2026-11-01", "2026-11-30")
        assert ok2
        assert picker.is_valid
        assert not picker._error_label.isVisibleTo(picker)
        assert emitted[-1] == ("2026-11-01", "2026-11-30")

        # Reset returns to All Time and emits (None, None).
        picker.reset()
        assert picker.preset_key == "all"
        assert picker.from_date is None
        assert picker.to_date is None
        assert emitted[-1] == (None, None)

        # Keyboard focus policies & accessible names.
        for ctrl in (picker._preset_combo, picker._start_edit, picker._end_edit, picker._reset_btn):
            assert ctrl.focusPolicy() == Qt.FocusPolicy.StrongFocus
            assert ctrl.accessibleName() != ""

        picker.set_preset("custom")
        picker._start_edit.setDate(QDate(2026, 10, 1))
        picker._end_edit.setDate(QDate(2026, 10, 15))
        assert picker.from_date == "2026-10-01"
        assert picker.to_date == "2026-10-15"

        with pytest.raises(ValueError, match="Unknown date range preset"):
            picker.set_preset("quarter")

        picker.apply_theme(DARK_PALETTE)
        picker.apply_theme(LIGHT_PALETTE)


@pytest.mark.ui
class TestKpiCardAndRiskGaugeBarD2:
    """Upgraded KpiCard (FinancialValue/tnum/loading/a11y) and RiskGaugeBar (RiskBadge)."""

    def test_kpi_card_financial_value_and_loading(self, qtbot: QtBot) -> None:
        card = KpiCard("Net Cash Flow", "-", icon_name="wallet")
        qtbot.addWidget(card)
        card.set_financial_value(-250_000, "INR", signed=True, semantic=True, hint="Deficit")
        assert card._value.text() == "-INR 2,500.00"
        assert "Net Cash Flow" in card.accessibleName()
        assert "Negative" in card.accessibleDescription()

        card.set_loading(True)
        assert "Loading" in card._value.text()

        card.set_value("INR 9,000.00", hint="Restored")
        assert card._value.text() == "INR 9,000.00"
        card.apply_theme(DARK_PALETTE)

    def test_risk_gauge_bar_pairs_badge_and_unavailable_state(self, qtbot: QtBot) -> None:
        gauge = RiskGaugeBar()
        qtbot.addWidget(gauge)
        assert gauge.badge.text == "Unassessed"
        assert "unassessed" in gauge.accessibleName().lower()

        gauge.set_score(78, "high")
        assert gauge.badge.text == "High"
        assert gauge.badge.icon_name == "risk"
        assert "78 out of 100" in gauge.accessibleName()
        assert "High risk" in gauge.accessibleName()

        gauge.set_unavailable("unavailable")
        assert gauge.badge.text == "Unavailable"
        gauge.apply_theme(DARK_PALETTE)
        gauge.apply_theme(LIGHT_PALETTE)


@pytest.mark.ui
class TestQtChartsD2:
    """Compact INR axes, exact hover tooltips, empty states, currency, and NoAnimation."""

    def test_bar_chart_axes_tooltips_empty_and_no_animation(self, qtbot: QtBot) -> None:
        chart = IncomeExpenseBarChart()
        qtbot.addWidget(chart)
        assert chart.is_empty
        assert chart._chart.animationOptions() == QChart.AnimationOption.NoAnimation

        chart.set_data(["Aug", "Sep"], [12_500_000, 4_500_000], [3_000_000, 2_100_050])
        assert not chart.is_empty
        y_axes = [a for a in chart._chart.axes(Qt.Orientation.Vertical) if isinstance(a, QCategoryAxis)]
        assert len(y_axes) == 1
        assert any(("k" in lbl or "L" in lbl) for lbl in y_axes[0].categoriesLabels())
        assert chart.format_bar_tooltip("Income", 0) == "Aug \u00b7 Income: INR 125,000.00"
        assert chart.format_bar_tooltip("Expense", 1) == "Sep \u00b7 Expense: INR 21,000.50"

        chart.apply_theme(DARK_PALETTE)
        chart.apply_theme(LIGHT_PALETTE)

    def test_line_chart_negative_values_zero_baseline_and_tooltip(self, qtbot: QtBot) -> None:
        chart = CashFlowLineChart()
        qtbot.addWidget(chart)
        assert chart.is_empty

        chart.set_data(["Aug", "Sep", "Oct"], [-650_000, 1_250_000, 800_000])
        assert not chart.is_empty
        assert chart._chart.animationOptions() == QChart.AnimationOption.NoAnimation
        assert len(chart._chart.series()) == 2  # Zero baseline + Net Cash Flow line
        assert chart.format_line_tooltip(0) == "Aug \u00b7 Net: -INR 6,500.00"
        assert chart.format_line_tooltip(1) == "Sep \u00b7 Net: +INR 12,500.00"
        chart.apply_theme(DARK_PALETTE)

    def test_forecast_band_chart_currency_and_tooltip(self, qtbot: QtBot) -> None:
        chart = ForecastBandChart()
        qtbot.addWidget(chart)
        assert chart.is_empty
        assert chart.currency == "INR"

        chart.set_data(
            ["Aug", "Sep", "Oct"],
            [(0, 2_000_000), (1, 2_500_000)],
            [(2, 2_100_000, 2_400_000, 2_700_000)],
            currency="USD",
        )
        assert not chart.is_empty
        assert chart.currency == "USD"
        assert chart._chart.animationOptions() == QChart.AnimationOption.NoAnimation
        assert "USD 20,000.00" in chart.format_forecast_tooltip(0, is_forecast=False)
        tip = chart.format_forecast_tooltip(2, is_forecast=True)
        assert "USD 24,000.00" in tip
        assert "USD 21,000.00" in tip and "USD 27,000.00" in tip
        from gramcred.presentation.design_system.formatters import format_compact_currency

        assert format_compact_currency(15_000_000, "INR") == "INR 1.5L"
        assert format_compact_currency(15_000_000, "USD") == "USD 150.0k"
        assert format_compact_currency(150_000_000, "USD") == "USD 1.5M"
        chart.apply_theme(DARK_PALETTE)
        chart.apply_theme(LIGHT_PALETTE)

    def test_risk_donut_empty_and_slice_tooltips(self, qtbot: QtBot) -> None:
        chart = RiskDonutChart()
        qtbot.addWidget(chart)
        assert chart.is_empty
        chart.set_counts(0, 0, 0)
        assert chart.is_empty

        chart.set_counts(low=3, medium=1, high=1)
        assert not chart.is_empty
        assert chart._chart.animationOptions() == QChart.AnimationOption.NoAnimation
        assert chart.format_slice_tooltip("Low", 3) == "Low Risk: 3 enterprises (60%)"
        assert chart.format_slice_tooltip("High", 1) == "High Risk: 1 enterprise (20%)"
        chart.apply_theme(DARK_PALETTE)
        chart.apply_theme(LIGHT_PALETTE)
