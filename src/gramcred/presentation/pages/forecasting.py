"""Forecasting page — Calm Precision Fintech horizon projections and band chart.

Uses existing ForecastingService and DataPipelineService with real stored
transactions. Never invents forecast values, confidence scores, or history.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gramcred.domain.entities.financial import TransactionType
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.charts import ForecastBandChart
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    KpiCard,
    SectionCard,
)
from gramcred.presentation.design_system.formatters import (
    format_currency,
    format_datetime_human,
)
from gramcred.presentation.design_system.icons import svg_icon
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)

if TYPE_CHECKING:
    from gramcred.domain.entities.forecasting import ForecastRun
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


def _short_month(ym: str) -> str:
    try:
        return date.fromisoformat(f"{ym}-01").strftime("%b %y")
    except ValueError:
        return ym


class ForecastingPage(QWidget):
    """Advisory cash-flow forecasting workspace backed by ForecastingService."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._runs: list[ForecastRun] = []
        self._palette: ColorPalette = LIGHT_PALETTE
        self._setup_ui()
        self.apply_theme(self._palette)

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        self._services = services
        self._actor = actor
        self.refresh()

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._refresh_btn.setIcon(svg_icon("refresh", palette.text_primary.hex(), size=15))
        self._empty.apply_theme(palette)
        self._advisory_banner.apply_theme(palette)
        for card in self._kpi_cards.values():
            card.apply_theme(palette)
        self._band_chart.apply_theme(palette)

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.xl)
        layout.setSpacing(SPACING.md)

        header = PageHeader(
            title="Forecasting",
            subtitle="Advisory cash-flow projections with uncertainty intervals and model provenance",
        )
        self._horizon_combo = QComboBox()
        self._horizon_combo.setMinimumWidth(120)
        for months in (3, 6, 12):
            self._horizon_combo.addItem(f"{months}-Month Horizon", months)
        header.add_action(self._horizon_combo)

        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setIconSize(QSize(15, 15))
        self._refresh_btn.clicked.connect(self.refresh)
        header.add_action(self._refresh_btn)

        self._run_btn = QPushButton("Run Forecast")
        self._run_btn.setObjectName("PrimaryButton")
        self._run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._run_btn.clicked.connect(self._run_forecast)
        header.add_action(self._run_btn)
        layout.addWidget(header)

        # Enterprise filter strip
        filter_card = QFrame()
        filter_card.setObjectName("SectionCard")
        filter_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        filter_row = QHBoxLayout(filter_card)
        filter_row.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        filter_row.setSpacing(SPACING.sm)
        filter_row.addWidget(QLabel("Enterprise:"))
        self._enterprise_combo = QComboBox()
        self._enterprise_combo.setMinimumWidth(280)
        self._enterprise_combo.currentIndexChanged.connect(self._load_runs)
        filter_row.addWidget(self._enterprise_combo, 1)
        self._meta_label = QLabel("")
        self._meta_label.setObjectName("MutedLabel")
        self._meta_label.setWordWrap(True)
        filter_row.addWidget(self._meta_label, 2)
        layout.addWidget(filter_card)

        self._advisory_banner = Banner(
            "Advisory baseline only: projections use the offline Moving Average model over "
            "versioned feature datasets derived from effective ledger transactions. Wide "
            "uncertainty bounds reflect historical volatility or limited history.",
            tone="info",
        )
        layout.addWidget(self._advisory_banner)

        self._empty = EmptyState(
            icon_char="forecasting",
            title="No forecasts yet",
            message=(
                "Select an enterprise with recorded transactions and run a baseline forecast "
                "to inspect projected cash flow and uncertainty bounds."
            ),
            action_label="Run Forecast",
        )
        self._empty.action_requested.connect(self._run_forecast)
        layout.addWidget(self._empty, 1)

        self._workspace = QWidget()
        ws = QVBoxLayout(self._workspace)
        ws.setContentsMargins(0, 0, 0, 0)
        ws.setSpacing(SPACING.md)

        # 4 KPI Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._kpi_cards: dict[str, KpiCard] = {
            "horizon": KpiCard("Horizon", "-", icon_name="forecasting", accent_tone="info"),
            "next_est": KpiCard("Next Period Est.", "-", icon_name="trending_up", accent_tone="primary"),
            "mae": KpiCard("Backtest MAE", "-", icon_name="analytics", accent_tone="warning"),
            "rmse": KpiCard("Backtest RMSE", "-", icon_name="risk", accent_tone="warning"),
        }
        for card in self._kpi_cards.values():
            kpi_row.addWidget(card)
        ws.addLayout(kpi_row)

        # Chart card
        chart_card = SectionCard(
            "Historical Actuals vs. Forecast Projection",
            "Solid line: actual monthly net cash flow · Dashed line & band: model estimate and interval",
        )
        self._band_chart = ForecastBandChart()
        self._band_chart.setMinimumHeight(290)
        chart_card.body_layout.addWidget(self._band_chart)
        ws.addWidget(chart_card)

        # Bottom Row: Forecast Schedule Table (2) | Run History & Provenance (1)
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(SPACING.md)

        tbl_card = SectionCard(
            "Forecast Schedule",
            "Exact period-level bounds and point estimates (INR)",
        )
        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(
            ["Period", "Lower Bound", "Point Estimate", "Upper Bound", "Band Width"]
        )
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.setMinimumHeight(210)
        th = self._table.horizontalHeader()
        for col in range(5):
            th.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        tbl_card.body_layout.addWidget(self._table)
        bottom_row.addWidget(tbl_card, 2)

        hist_card = SectionCard(
            "Run History & Provenance",
            "Select a persisted run to compare",
        )
        self._history_list = QListWidget()
        self._history_list.setMinimumHeight(130)
        self._history_list.currentRowChanged.connect(self._on_run_selected)
        hist_card.body_layout.addWidget(self._history_list)
        self._provenance_label = QLabel("")
        self._provenance_label.setObjectName("MutedLabel")
        self._provenance_label.setWordWrap(True)
        hist_card.body_layout.addWidget(self._provenance_label)
        bottom_row.addWidget(hist_card, 1)
        ws.addLayout(bottom_row)

        self._workspace.hide()
        layout.addWidget(self._workspace)

        scroll.setWidget(container)
        root.addWidget(scroll)

    def refresh(self) -> None:
        current = str(self._enterprise_combo.currentData() or "")
        self._enterprise_combo.blockSignals(True)
        self._enterprise_combo.clear()
        has_ctx = self._services is not None and self._actor is not None
        self._run_btn.setEnabled(has_ctx)
        if has_ctx and self._services is not None and self._actor is not None:
            try:
                ents = self._services.enterprises.list_enterprises(self._actor, limit=500)
            except AuthorizationError:
                ents = []
            sel_idx = 0
            for idx, ent in enumerate(ents):
                self._enterprise_combo.addItem(f"{ent.code} — {ent.name}", ent.id)
                if ent.id == current:
                    sel_idx = idx
            self._enterprise_combo.setCurrentIndex(sel_idx)
        self._enterprise_combo.blockSignals(False)
        self._load_runs()

    def _load_runs(self) -> None:
        if self._services is None or self._actor is None:
            self._runs = []
            self._workspace.hide()
            self._empty.show()
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            self._runs = []
            self._meta_label.setText("")
            self._workspace.hide()
            self._empty.show()
            return

        try:
            self._runs = self._services.forecasting.list_runs(self._actor, ent_id, limit=20)
        except AuthorizationError as exc:
            self._runs = []
            self._meta_label.setText(f"Permission denied: {exc}")
            self._workspace.hide()
            self._empty.show()
            return

        if not self._runs:
            self._meta_label.setText("No persisted forecast runs for this enterprise.")
            self._table.setRowCount(0)
            self._workspace.hide()
            self._empty.show()
            return

        self._empty.hide()
        self._workspace.show()
        self._history_list.blockSignals(True)
        self._history_list.clear()
        for run in self._runs:
            item = QListWidgetItem(
                f"{run.horizon_months}m · {format_datetime_human(run.created_at, include_time=False)}"
            )
            item.setToolTip(f"Model: {run.model_name} v{run.model_version}\nSHA: {run.dataset_sha256[:16]}")
            self._history_list.addItem(item)
        self._history_list.setCurrentRow(0)
        self._history_list.blockSignals(False)
        self._display_run(self._runs[0], ent_id)

    def _on_run_selected(self, row: int) -> None:
        ent_id = self._enterprise_combo.currentData()
        if isinstance(ent_id, str) and 0 <= row < len(self._runs):
            self._display_run(self._runs[row], ent_id)

    def _display_run(self, run: ForecastRun, enterprise_id: str) -> None:
        self._meta_label.setText(
            f"Model: {run.model_name} v{run.model_version} · {run.data_quality_note}"
        )
        self._kpi_cards["horizon"].set_value(
            f"{run.horizon_months} Months",
            hint=format_datetime_human(run.created_at, include_time=False),
        )
        if run.points:
            first = run.points[0]
            self._kpi_cards["next_est"].set_value(
                format_currency(first.point_estimate_minor),
                hint=f"Period: {first.period}",
            )
        else:
            self._kpi_cards["next_est"].set_value("-")

        if run.metrics is not None:
            mape_txt = (
                f"MAPE: {run.metrics.mape_pct:.1f}%"
                if run.metrics.mape_pct is not None
                else "MAPE: N/A (zero actuals)"
            )
            self._kpi_cards["mae"].set_value(
                format_currency(run.metrics.mae_minor),
                hint=f"{run.metrics.eval_periods} holdout period(s)",
            )
            self._kpi_cards["rmse"].set_value(
                format_currency(run.metrics.rmse_minor),
                hint=mape_txt,
            )
        else:
            self._kpi_cards["mae"].set_value("N/A", hint="Insufficient history for backtest")
            self._kpi_cards["rmse"].set_value("N/A", hint="Need ≥ 3 monthly periods")

        self._provenance_label.setText(
            f"Dataset SHA-256: {run.dataset_sha256[:16]}...\n"
            f"Methodology: {run.model_name} v{run.model_version}\n"
            f"Note: {run.data_quality_note}"
        )

        # Populate table
        self._table.setRowCount(len(run.points))
        for idx, pt in enumerate(run.points):
            width = pt.upper_bound_minor - pt.lower_bound_minor
            p_item = QTableWidgetItem(_short_month(pt.period))
            lo_item = QTableWidgetItem(format_currency(pt.lower_bound_minor))
            est_item = QTableWidgetItem(format_currency(pt.point_estimate_minor))
            hi_item = QTableWidgetItem(format_currency(pt.upper_bound_minor))
            w_item = QTableWidgetItem(format_currency(width))
            for col_item in (lo_item, est_item, hi_item, w_item):
                col_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(idx, 0, p_item)
            self._table.setItem(idx, 1, lo_item)
            self._table.setItem(idx, 2, est_item)
            self._table.setItem(idx, 3, hi_item)
            self._table.setItem(idx, 4, w_item)

        # Build REAL historical monthly actuals strictly via FinancialService
        monthly_net: dict[str, int] = defaultdict(int)
        if self._services is not None and self._actor is not None:
            try:
                txs = self._services.financials.list_transactions(
                    self._actor, enterprise_id, limit=5000
                )
                reversed_ids = {t.reversal_of_id for t in txs if t.reversal_of_id is not None}
                for tx in txs:
                    if tx.tx_type == TransactionType.REVERSAL or tx.id in reversed_ids:
                        continue
                    ym = tx.occurred_on[:7]
                    if tx.tx_type == TransactionType.INCOME:
                        monthly_net[ym] += tx.amount_minor
                    elif tx.tx_type == TransactionType.EXPENSE:
                        monthly_net[ym] -= tx.amount_minor
            except AuthorizationError:
                monthly_net = {}

        hist_months = sorted(monthly_net.keys())[-12:]
        labels = [_short_month(m) for m in hist_months]
        actual_pts = [(i, monthly_net[m]) for i, m in enumerate(hist_months)]
        offset = len(hist_months)
        fcst_pts = []
        for step_idx, pt in enumerate(run.points):
            labels.append(_short_month(pt.period))
            fcst_pts.append(
                (offset + step_idx, pt.lower_bound_minor, pt.point_estimate_minor, pt.upper_bound_minor)
            )
        self._band_chart.set_data(labels, actual_pts, fcst_pts)

    def _run_forecast(self) -> None:
        if self._services is None or self._actor is None:
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            return
        horizon = int(self._horizon_combo.currentData() or 3)
        try:
            dataset = self._services.pipeline.build_feature_dataset(
                enterprise_id=ent_id,
                location_key="default",
                commodity="general",
                start_date="2020-01-01",
                end_date=date.today().isoformat(),
            )
            self._services.forecasting.run_forecast(
                self._actor,
                enterprise_id=ent_id,
                dataset_id=dataset.id,
                horizon_months=horizon,
            )
            self._load_runs()
        except (ValueError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Forecast Error", str(exc))
