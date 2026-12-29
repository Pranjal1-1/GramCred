"""Theme-aware financial visualizations built with PySide6.QtCharts.

Provides reusable, crisp desktop charts for Phases C and D:
- ``IncomeExpenseBarChart`` (grouped bars with compact INR Y-axis & exact tooltips)
- ``CashFlowLineChart`` (trend curve with zero-baseline & exact tooltips)
- ``ForecastBandChart`` (actuals + forecast + shaded band + configurable currency)
- ``RiskDonutChart`` (portfolio risk band distribution with exact tooltips)

All charts disable animations (``NoAnimation``) for calm precision & reduced-motion
compatibility and display an honest built-in empty state when no data is present.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCharts import (
    QAreaSeries,
    QBarCategoryAxis,
    QBarSeries,
    QBarSet,
    QCategoryAxis,
    QChart,
    QChartView,
    QLineSeries,
    QPieSeries,
    QPieSlice,
)
from PySide6.QtCore import QMargins, QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QCursor, QFont, QPainter, QPen
from PySide6.QtWidgets import QLabel, QStackedLayout, QToolTip, QWidget

from gramcred.presentation.design_system.formatters import (
    format_compact_currency,
    format_currency,
)
from gramcred.presentation.design_system.tokens import LIGHT_PALETTE, TYPOGRAPHY, ColorPalette

if TYPE_CHECKING:
    from collections.abc import Sequence


def _to_qcolor(c: object) -> QColor:
    return QColor(c.r, c.g, c.b, c.a)  # type: ignore[attr-defined]


def _style_chart_base(chart: QChart, palette: ColorPalette) -> None:
    chart.setAnimationOptions(QChart.AnimationOption.NoAnimation)
    chart.setBackgroundVisible(False)
    chart.setPlotAreaBackgroundVisible(False)
    chart.setMargins(QMargins(18, 10, 12, 8))
    chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
    chart.legend().setLabelColor(_to_qcolor(palette.text_secondary))
    chart.legend().setFont(QFont(TYPOGRAPHY.family, 9))


def _nice_step(span: float, target_ticks: int = 4) -> float:
    """Compute a clean 1/2/5 x 10^k tick step for readable currency axes."""
    if span <= 0:
        return 100.0
    raw = span / max(1, target_ticks)
    exp = math.floor(math.log10(raw))
    base = 10.0**exp
    frac = raw / base
    if frac <= 1.0:
        nice = 1.0
    elif frac <= 2.0:
        nice = 2.0
    elif frac <= 5.0:
        nice = 5.0
    else:
        nice = 10.0
    return nice * base


def _build_currency_y_axis(
    min_major: float,
    max_major: float,
    currency: str,
    palette: ColorPalette,
    *,
    target_ticks: int = 4,
) -> QCategoryAxis:
    """Create a ``QCategoryAxis`` displaying compact INR ticks at exact coordinates."""
    if max_major <= min_major:
        max_major = min_major + 100.0
    span = max_major - min_major
    step = _nice_step(span, target_ticks=target_ticks)
    axis_min = math.floor(min_major / step) * step
    axis_max = math.ceil(max_major / step) * step
    if axis_max <= axis_min:
        axis_max = axis_min + step

    axis_y = QCategoryAxis()
    axis_y.setLabelsPosition(QCategoryAxis.AxisLabelsPosition.AxisLabelsPositionOnValue)
    axis_y.setRange(axis_min, axis_max)
    axis_y.setLabelsColor(_to_qcolor(palette.chart_axis))
    axis_y.setLabelsFont(QFont(TYPOGRAPHY.family, 9))
    axis_y.setGridLinePen(QPen(_to_qcolor(palette.chart_grid)))
    axis_y.setLineVisible(False)
    axis_y.setStartValue(axis_min)

    tick_count = max(1, round((axis_max - axis_min) / step))
    for i in range(tick_count + 1):
        val = axis_min + i * step
        minor = round(val * 100)
        axis_y.append(format_compact_currency(minor, currency), val)
    return axis_y


def _show_tooltip(widget: QWidget, text: str, visible: bool) -> None:
    if visible and text:
        QToolTip.showText(QCursor.pos(), text, widget)
    else:
        QToolTip.hideText()


class _BaseChartWidget(QWidget):
    """Thin host widget embedding an anti-aliased QChartView plus built-in empty state."""

    def __init__(
        self,
        *,
        empty_text: str = "No data available to display.",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette: ColorPalette = LIGHT_PALETTE
        self._chart = QChart()
        self._view = QChartView(self._chart)
        self._view.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._view.setStyleSheet("background: transparent; border: none;")

        self._empty_label = QLabel(empty_text)
        self._empty_label.setObjectName("MutedLabel")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setWordWrap(True)

        self._stack = QStackedLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)
        self._stack.addWidget(self._view)
        self._stack.addWidget(self._empty_label)
        self._stack.setCurrentWidget(self._empty_label)

        self.setMinimumHeight(230)
        _style_chart_base(self._chart, self._palette)

    @property
    def is_empty(self) -> bool:
        return self._stack.currentWidget() is self._empty_label

    def set_empty_text(self, text: str) -> None:
        self._empty_label.setText(text)

    def _set_empty(self, empty: bool) -> None:
        self._stack.setCurrentWidget(self._empty_label if empty else self._view)

    def _reset_chart(self) -> QChart:
        """Replace the QChart instance to avoid orphaned Qt 6.11 axis items on redraw."""
        old_chart = self._chart
        new_chart = QChart()
        self._chart = new_chart
        self._view.setChart(new_chart)
        old_chart.deleteLater()
        _style_chart_base(new_chart, self._palette)
        return new_chart

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._render()

    def _render(self) -> None:
        raise NotImplementedError


class IncomeExpenseBarChart(_BaseChartWidget):
    """Grouped bar chart comparing monthly Income vs. Expense."""

    def __init__(self, currency: str = "INR", parent: QWidget | None = None) -> None:
        super().__init__(
            empty_text="Record dated transactions to visualize monthly income vs. expenses.",
            parent=parent,
        )
        self._currency = currency
        self._labels: list[str] = []
        self._income_minor: list[int] = []
        self._expense_minor: list[int] = []

    def set_data(
        self,
        labels: Sequence[str],
        income_minor: Sequence[int],
        expense_minor: Sequence[int],
        *,
        currency: str = "INR",
    ) -> None:
        self._currency = currency
        self._labels = list(labels)
        self._income_minor = [int(v) for v in income_minor]
        self._expense_minor = [int(v) for v in expense_minor]
        self._render()

    def format_bar_tooltip(self, series_name: str, index: int) -> str:
        """Format exact hover tooltip text for one bar."""
        if not (0 <= index < len(self._labels)):
            return ""
        values = self._income_minor if series_name == "Income" else self._expense_minor
        if not (0 <= index < len(values)):
            return ""
        exact = format_currency(values[index], self._currency)
        return f"{self._labels[index]} \u00b7 {series_name}: {exact}"

    def _render(self) -> None:
        p = self._palette
        self._reset_chart()

        if not self._labels:
            self._set_empty(True)
            return
        self._set_empty(False)

        inc_set = QBarSet("Income")
        inc_set.setColor(_to_qcolor(p.chart_income))
        inc_set.setBorderColor(_to_qcolor(p.chart_income))
        exp_set = QBarSet("Expense")
        exp_set.setColor(_to_qcolor(p.chart_expense))
        exp_set.setBorderColor(_to_qcolor(p.chart_expense))

        for val in self._income_minor:
            inc_set.append(val / 100.0)
        for val in self._expense_minor:
            exp_set.append(val / 100.0)

        inc_set.hovered.connect(
            lambda status, idx: _show_tooltip(
                self._view, self.format_bar_tooltip("Income", idx), status
            )
        )
        exp_set.hovered.connect(
            lambda status, idx: _show_tooltip(
                self._view, self.format_bar_tooltip("Expense", idx), status
            )
        )

        series = QBarSeries()
        series.setBarWidth(0.68)
        series.append(inc_set)
        series.append(exp_set)

        axis_x = QBarCategoryAxis()
        axis_x.append(self._labels)
        axis_x.setLabelsColor(_to_qcolor(p.chart_axis))
        axis_x.setLinePen(QPen(_to_qcolor(p.border_subtle)))
        axis_x.setGridLineVisible(False)

        all_major = [v / 100.0 for v in self._income_minor + self._expense_minor]
        max_val = max(all_major, default=0.0)
        upper = max_val * 1.15 if max_val > 0 else 100.0
        axis_y = _build_currency_y_axis(0.0, upper, self._currency, p)

        # Register both axes before adding QBarSeries so Qt computes full label width.
        self._chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        self._chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
        self._chart.addSeries(series)
        series.attachAxis(axis_x)
        series.attachAxis(axis_y)


class CashFlowLineChart(_BaseChartWidget):
    """Line trend chart for net cash flow across periods with zero baseline."""

    def __init__(self, currency: str = "INR", parent: QWidget | None = None) -> None:
        super().__init__(
            empty_text="Record dated transactions to display cash-flow trends.",
            parent=parent,
        )
        self._currency = currency
        self._labels: list[str] = []
        self._net_minor: list[int] = []

    def set_data(
        self,
        labels: Sequence[str],
        net_minor: Sequence[int],
        *,
        currency: str = "INR",
    ) -> None:
        self._currency = currency
        self._labels = list(labels)
        self._net_minor = [int(v) for v in net_minor]
        self._render()

    def format_line_tooltip(self, index: int) -> str:
        """Format exact hover tooltip text for one cash-flow period."""
        if not (0 <= index < len(self._labels) and 0 <= index < len(self._net_minor)):
            return ""
        exact = format_currency(self._net_minor[index], self._currency, signed=True)
        return f"{self._labels[index]} \u00b7 Net: {exact}"

    def _render(self) -> None:
        p = self._palette
        self._reset_chart()

        if not self._labels:
            self._set_empty(True)
            return
        self._set_empty(False)

        line = QLineSeries()
        line.setName(f"Net Cash Flow ({self._currency})")
        line.setPen(QPen(_to_qcolor(p.chart_net), 2.5))
        line.setPointsVisible(True)
        for idx, val in enumerate(self._net_minor):
            line.append(float(idx), val / 100.0)
        line.hovered.connect(
            lambda pt, state: _show_tooltip(
                self._view, self.format_line_tooltip(round(pt.x())), state
            )
        )

        axis_x = QBarCategoryAxis()
        axis_x.append(self._labels)
        axis_x.setLabelsColor(_to_qcolor(p.chart_axis))
        axis_x.setLinePen(QPen(_to_qcolor(p.border_subtle)))
        axis_x.setGridLineVisible(False)
        self._chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)

        vals = [v / 100.0 for v in self._net_minor]
        lo = min([*vals, 0.0])
        hi = max([*vals, 100.0])
        pad = max(10.0, (hi - lo) * 0.14)
        axis_y = _build_currency_y_axis(lo - pad if lo < 0 else 0.0, hi + pad, self._currency, p)
        self._chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)

        if lo < 0 and len(self._labels) > 1:
            zero_line = QLineSeries()
            zero_line.setPen(QPen(_to_qcolor(p.text_tertiary), 1.0, Qt.PenStyle.DotLine))
            zero_line.append(0.0, 0.0)
            zero_line.append(float(len(self._labels) - 1), 0.0)
            self._chart.addSeries(zero_line)
            zero_line.attachAxis(axis_x)
            zero_line.attachAxis(axis_y)
            for marker in self._chart.legend().markers(zero_line):
                marker.setVisible(False)

        self._chart.addSeries(line)
        line.attachAxis(axis_x)
        line.attachAxis(axis_y)


class ForecastBandChart(_BaseChartWidget):
    """Historical actuals + predicted forecast line with shaded uncertainty band."""

    def __init__(self, currency: str = "INR", parent: QWidget | None = None) -> None:
        super().__init__(
            empty_text="Run a forecast to visualize historical actuals and projections.",
            parent=parent,
        )
        self._currency = currency
        self._labels: list[str] = []
        self._actuals: list[tuple[int, int]] = []
        self._forecast: list[tuple[int, int, int, int]] = []
        # Retain Python/Qt ownership of QAreaSeries sub-series to prevent premature GC crashes.
        self._series_refs: list[object] = []

    @property
    def currency(self) -> str:
        return self._currency

    def set_data(
        self,
        labels: Sequence[str],
        actual_points: Sequence[tuple[int, int]],
        forecast_points: Sequence[tuple[int, int, int, int]],
        *,
        currency: str | None = None,
    ) -> None:
        """Accept ``(index, minor)`` actuals and ``(index, lo, point, hi)`` forecast tuples."""
        if currency is not None:
            self._currency = currency.strip().upper() or "INR"
        self._labels = list(labels)
        self._actuals = [(int(i), int(v)) for i, v in actual_points]
        self._forecast = [
            (int(i), int(lo), int(pt), int(hi)) for i, lo, pt, hi in forecast_points
        ]
        self._render()

    def format_forecast_tooltip(self, index: int, *, is_forecast: bool) -> str:
        """Format exact hover tooltip for actual or predicted forecast points."""
        if not (0 <= index < len(self._labels)):
            return ""
        label = self._labels[index]
        if is_forecast:
            for idx, lo, pt, hi in self._forecast:
                if idx == index:
                    return (
                        f"{label} \u00b7 Forecast: {format_currency(pt, self._currency)}\n"
                        f"Range: {format_currency(lo, self._currency)} to "
                        f"{format_currency(hi, self._currency)}"
                    )
        else:
            for idx, val in self._actuals:
                if idx == index:
                    return f"{label} \u00b7 Actual: {format_currency(val, self._currency)}"
        return ""

    def _render(self) -> None:
        p = self._palette
        self._reset_chart()

        if not self._labels or (not self._actuals and not self._forecast):
            self._set_empty(True)
            return
        self._set_empty(False)

        upper = QLineSeries(self._chart)
        lower = QLineSeries(self._chart)
        pred = QLineSeries(self._chart)
        pred.setName("Predicted")
        pred.setPen(QPen(_to_qcolor(p.chart_forecast), 2.4, Qt.PenStyle.DashLine))
        pred.setPointsVisible(True)

        actual = QLineSeries(self._chart)
        actual.setName("Historical Actual")
        actual.setPen(QPen(_to_qcolor(p.chart_net), 2.4))
        actual.setPointsVisible(True)

        all_vals: list[float] = []
        for idx, val in self._actuals:
            fv = val / 100.0
            actual.append(float(idx), fv)
            all_vals.append(fv)

        if self._actuals and self._forecast:
            last_i, last_v = self._actuals[-1]
            lv = last_v / 100.0
            pred.append(float(last_i), lv)
            upper.append(float(last_i), lv)
            lower.append(float(last_i), lv)

        for idx, lo, pt, hi in self._forecast:
            lo_f, pt_f, hi_f = lo / 100.0, pt / 100.0, hi / 100.0
            lower.append(float(idx), lo_f)
            pred.append(float(idx), pt_f)
            upper.append(float(idx), hi_f)
            all_vals.extend([lo_f, pt_f, hi_f])

        actual.hovered.connect(
            lambda pt_obj, state: _show_tooltip(
                self._view,
                self.format_forecast_tooltip(round(pt_obj.x()), is_forecast=False),
                state,
            )
        )
        pred.hovered.connect(
            lambda pt_obj, state: _show_tooltip(
                self._view,
                self.format_forecast_tooltip(round(pt_obj.x()), is_forecast=True),
                state,
            )
        )

        band = QAreaSeries(upper, lower)
        band.setParent(self._chart)
        band.setName("Uncertainty Band")
        band.setBrush(QBrush(_to_qcolor(p.chart_band)))
        band.setPen(QPen(Qt.PenStyle.NoPen))
        self._series_refs = [upper, lower, band, actual, pred]

        axis_x = QBarCategoryAxis()
        axis_x.append(self._labels)
        axis_x.setLabelsColor(_to_qcolor(p.chart_axis))
        axis_x.setGridLineVisible(False)
        axis_x.setLinePen(QPen(_to_qcolor(p.border_subtle)))

        lo_v = min(all_vals or [0.0])
        hi_v = max(all_vals or [100.0])
        pad = max(10.0, (hi_v - lo_v) * 0.14)
        axis_y = _build_currency_y_axis(lo_v - pad, hi_v + pad, self._currency, p)

        self._chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        self._chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)

        if lo_v < 0 < hi_v and len(self._labels) > 1:
            zero_line = QLineSeries(self._chart)
            zero_line.setPen(QPen(_to_qcolor(p.text_tertiary), 1.0, Qt.PenStyle.DotLine))
            zero_line.append(QPointF(0.0, 0.0))
            zero_line.append(QPointF(float(len(self._labels) - 1), 0.0))
            self._chart.addSeries(zero_line)
            zero_line.attachAxis(axis_x)
            zero_line.attachAxis(axis_y)
            for marker in self._chart.legend().markers(zero_line):
                marker.setVisible(False)
            self._series_refs.append(zero_line)

        for s in (band, actual, pred):
            self._chart.addSeries(s)
            s.attachAxis(axis_x)
            s.attachAxis(axis_y)


class RiskDonutChart(_BaseChartWidget):
    """Portfolio risk distribution donut chart (Low / Medium / High)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            empty_text="No risk assessments recorded yet.",
            parent=parent,
        )
        self._low = 0
        self._medium = 0
        self._high = 0

    def set_counts(self, low: int, medium: int, high: int) -> None:
        self._low = max(0, int(low))
        self._medium = max(0, int(medium))
        self._high = max(0, int(high))
        self._render()

    def format_slice_tooltip(self, band_label: str, count: int) -> str:
        """Format exact hover tooltip for one risk distribution slice."""
        total = self._low + self._medium + self._high
        pct = (count * 100 // total) if total > 0 else 0
        noun = "enterprise" if count == 1 else "enterprises"
        return f"{band_label} Risk: {count} {noun} ({pct}%)"

    def _render(self) -> None:
        p = self._palette
        self._reset_chart()

        total = self._low + self._medium + self._high
        if total == 0:
            self._set_empty(True)
            return
        self._set_empty(False)

        series = QPieSeries()
        series.setHoleSize(0.58)
        items = [
            ("Low", self._low, p.risk_low),
            ("Medium", self._medium, p.risk_medium),
            ("High", self._high, p.risk_high),
        ]
        for band_label, count, color in items:
            if count <= 0:
                continue
            slc: QPieSlice = series.append(f"{band_label} ({count})", count)
            slc.setColor(_to_qcolor(color))
            slc.setBorderColor(_to_qcolor(p.surface))
            slc.setBorderWidth(2)
            slc.hovered.connect(
                lambda state, b=band_label, c=count: _show_tooltip(
                    self._view, self.format_slice_tooltip(b, c), state
                )
            )
        self._chart.addSeries(series)


__all__ = [
    "CashFlowLineChart",
    "ForecastBandChart",
    "IncomeExpenseBarChart",
    "RiskDonutChart",
    "format_compact_currency",
]
