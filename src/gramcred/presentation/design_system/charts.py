"""Theme-aware financial visualizations built with PySide6.QtCharts.

Provides reusable, crisp desktop charts for Stages C and D:
- IncomeExpenseBarChart (grouped bars)
- CashFlowLineChart (smooth trend curve)
- ForecastBandChart (historical actuals + predicted line + shaded uncertainty band)
- RiskDonutChart (portfolio risk band distribution)
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCharts import (
    QAreaSeries,
    QBarCategoryAxis,
    QBarSeries,
    QBarSet,
    QChart,
    QChartView,
    QLineSeries,
    QPieSeries,
    QValueAxis,
)
from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QVBoxLayout, QWidget

from gramcred.presentation.design_system.formatters import format_compact_currency
from gramcred.presentation.design_system.tokens import LIGHT_PALETTE, TYPOGRAPHY, ColorPalette

if TYPE_CHECKING:
    from collections.abc import Sequence


def _to_qcolor(c: object) -> QColor:
    return QColor(c.r, c.g, c.b, c.a)  # type: ignore[attr-defined]


def _style_chart_base(chart: QChart, palette: ColorPalette) -> None:
    chart.setBackgroundVisible(False)
    chart.setPlotAreaBackgroundVisible(False)
    chart.setMargins(QMargins(6, 6, 6, 6))
    chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
    chart.legend().setLabelColor(_to_qcolor(palette.text_secondary))
    font = QFont(TYPOGRAPHY.family, 9)
    chart.legend().setFont(font)


class _BaseChartWidget(QWidget):
    """Thin host widget embedding a transparent anti-aliased QChartView."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette: ColorPalette = LIGHT_PALETTE
        self._chart = QChart()
        self._view = QChartView(self._chart)
        self._view.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._view.setStyleSheet("background: transparent; border: none;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)
        self.setMinimumHeight(210)
        _style_chart_base(self._chart, self._palette)

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._render()

    def _render(self) -> None:
        raise NotImplementedError


class IncomeExpenseBarChart(_BaseChartWidget):
    """Grouped bar chart comparing monthly Income vs. Expense."""

    def __init__(self, currency: str = "INR", parent: QWidget | None = None) -> None:
        super().__init__(parent)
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
        self._income_minor = list(income_minor)
        self._expense_minor = list(expense_minor)
        self._render()

    def _render(self) -> None:
        p = self._palette
        self._chart.removeAllSeries()
        for axis in list(self._chart.axes()):
            self._chart.removeAxis(axis)
        _style_chart_base(self._chart, p)

        if not self._labels:
            return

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

        series = QBarSeries()
        series.setBarWidth(0.68)
        series.append(inc_set)
        series.append(exp_set)
        self._chart.addSeries(series)

        axis_x = QBarCategoryAxis()
        axis_x.append(self._labels)
        axis_x.setLabelsColor(_to_qcolor(p.chart_axis))
        axis_x.setLinePen(QPen(_to_qcolor(p.border_subtle)))
        axis_x.setGridLineVisible(False)
        self._chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        series.attachAxis(axis_x)

        max_val = max(
            [v / 100.0 for v in self._income_minor + self._expense_minor] or [100.0]
        )
        axis_y = QValueAxis()
        axis_y.setRange(0.0, max_val * 1.18 if max_val > 0 else 100.0)
        axis_y.setLabelsColor(_to_qcolor(p.chart_axis))
        axis_y.setGridLinePen(QPen(_to_qcolor(p.chart_grid)))
        axis_y.setLineVisible(False)
        axis_y.setLabelFormat("%.0f")
        axis_y.applyNiceNumbers()
        self._chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
        series.attachAxis(axis_y)


class CashFlowLineChart(_BaseChartWidget):
    """Line trend chart for net cash flow across periods."""

    def __init__(self, currency: str = "INR", parent: QWidget | None = None) -> None:
        super().__init__(parent)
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
        self._net_minor = list(net_minor)
        self._render()

    def _render(self) -> None:
        p = self._palette
        self._chart.removeAllSeries()
        for axis in list(self._chart.axes()):
            self._chart.removeAxis(axis)
        _style_chart_base(self._chart, p)

        if not self._labels:
            return

        line = QLineSeries()
        line.setName(f"Net Cash Flow ({self._currency})")
        pen = QPen(_to_qcolor(p.chart_net), 2.5)
        line.setPen(pen)
        line.setPointsVisible(True)
        for idx, val in enumerate(self._net_minor):
            line.append(float(idx), val / 100.0)

        self._chart.addSeries(line)

        axis_x = QBarCategoryAxis()
        axis_x.append(self._labels)
        axis_x.setLabelsColor(_to_qcolor(p.chart_axis))
        axis_x.setLinePen(QPen(_to_qcolor(p.border_subtle)))
        axis_x.setGridLineVisible(False)
        self._chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        line.attachAxis(axis_x)

        vals = [v / 100.0 for v in self._net_minor]
        lo = min([*vals, 0.0])
        hi = max([*vals, 100.0])
        pad = max(10.0, (hi - lo) * 0.16)
        axis_y = QValueAxis()
        axis_y.setRange(lo - pad if lo < 0 else 0.0, hi + pad)
        axis_y.setLabelsColor(_to_qcolor(p.chart_axis))
        axis_y.setGridLinePen(QPen(_to_qcolor(p.chart_grid)))
        axis_y.setLineVisible(False)
        axis_y.setLabelFormat("%.0f")
        axis_y.applyNiceNumbers()
        self._chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
        line.attachAxis(axis_y)


class ForecastBandChart(_BaseChartWidget):
    """Historical actuals + predicted forecast line with shaded uncertainty band."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._labels: list[str] = []
        self._actuals: list[tuple[int, float]] = []
        self._forecast: list[tuple[int, float, float, float]] = []
        # Retain Python/Qt ownership of QAreaSeries sub-series to prevent premature GC crashes.
        self._series_refs: list[object] = []

    def set_data(
        self,
        labels: Sequence[str],
        actual_points: Sequence[tuple[int, int]],
        forecast_points: Sequence[tuple[int, int, int, int]],
    ) -> None:
        """Accept ``(index, minor)`` actuals and ``(index, lo, point, hi)`` forecast tuples."""
        self._labels = list(labels)
        self._actuals = [(i, v / 100.0) for i, v in actual_points]
        self._forecast = [(i, lo / 100.0, pt / 100.0, hi / 100.0) for i, lo, pt, hi in forecast_points]
        self._render()

    def _render(self) -> None:
        p = self._palette
        self._chart.removeAllSeries()
        self._series_refs.clear()
        for axis in list(self._chart.axes()):
            self._chart.removeAxis(axis)
        _style_chart_base(self._chart, p)

        if not self._labels:
            return

        upper = QLineSeries(self._chart)
        lower = QLineSeries(self._chart)
        pred = QLineSeries(self._chart)
        pred.setName("Predicted")
        pred_pen = QPen(_to_qcolor(p.chart_forecast), 2.4, Qt.PenStyle.DashLine)
        pred.setPen(pred_pen)
        pred.setPointsVisible(True)

        actual = QLineSeries(self._chart)
        actual.setName("Historical Actual")
        actual.setPen(QPen(_to_qcolor(p.chart_net), 2.4))
        actual.setPointsVisible(True)

        all_vals: list[float] = []
        for idx, val in self._actuals:
            actual.append(float(idx), val)
            all_vals.append(val)

        if self._actuals and self._forecast:
            last_i, last_v = self._actuals[-1]
            pred.append(float(last_i), last_v)
            upper.append(float(last_i), last_v)
            lower.append(float(last_i), last_v)

        for idx, lo, pt, hi in self._forecast:
            lower.append(float(idx), lo)
            pred.append(float(idx), pt)
            upper.append(float(idx), hi)
            all_vals.extend([lo, pt, hi])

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
        pad = max(10.0, (hi_v - lo_v) * 0.16)
        axis_y = QValueAxis()
        axis_y.setRange(lo_v - pad, hi_v + pad)
        axis_y.setLabelsColor(_to_qcolor(p.chart_axis))
        axis_y.setGridLinePen(QPen(_to_qcolor(p.chart_grid)))
        axis_y.setLineVisible(False)
        axis_y.setLabelFormat("%.0f")
        axis_y.applyNiceNumbers()

        self._chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        self._chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)

        for s in (band, actual, pred):
            self._chart.addSeries(s)
            s.attachAxis(axis_x)
            s.attachAxis(axis_y)


class RiskDonutChart(_BaseChartWidget):
    """Portfolio risk distribution donut chart (Low / Medium / High)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._low = 0
        self._medium = 0
        self._high = 0

    def set_counts(self, low: int, medium: int, high: int) -> None:
        self._low = max(0, int(low))
        self._medium = max(0, int(medium))
        self._high = max(0, int(high))
        self._render()

    def _render(self) -> None:
        p = self._palette
        self._chart.removeAllSeries()
        for axis in list(self._chart.axes()):
            self._chart.removeAxis(axis)
        _style_chart_base(self._chart, p)

        series = QPieSeries()
        series.setHoleSize(0.58)
        items = [
            (f"Low ({self._low})", self._low, p.risk_low),
            (f"Medium ({self._medium})", self._medium, p.risk_medium),
            (f"High ({self._high})", self._high, p.risk_high),
        ]
        total = self._low + self._medium + self._high
        if total == 0:
            s = series.append("No Assessments", 1)
            s.setColor(_to_qcolor(p.surface_sunken))
            s.setBorderColor(_to_qcolor(p.border_subtle))
        else:
            for label, count, color in items:
                if count <= 0:
                    continue
                slc = series.append(label, count)
                slc.setColor(_to_qcolor(color))
                slc.setBorderColor(_to_qcolor(p.surface))
                slc.setBorderWidth(2)
        self._chart.addSeries(series)


__all__ = [
    "CashFlowLineChart",
    "ForecastBandChart",
    "IncomeExpenseBarChart",
    "RiskDonutChart",
    "format_compact_currency",
]
