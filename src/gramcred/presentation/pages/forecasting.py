"""Forecasting page — Calm Precision Fintech horizon projections and band chart.

Uses existing ForecastingService, DataPipelineService, and SQL-aggregated
monthly ledger flows via FinancialService. Offloads dataset build and forecast
execution onto DbExecutor with cooperative cancellation and stale-result guards.
Never invents forecast values, confidence scores, or historical records.
"""

from __future__ import annotations

import re
import threading
import weakref
from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.charts import ForecastBandChart
from gramcred.presentation.design_system.components.data_table import ColumnDef, DataTable
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_container import PageContainer
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    KpiCard,
    SectionCard,
    StatusBadge,
)
from gramcred.presentation.design_system.db_executor import (
    DbExecutor,
    DbTaskCancelledError,
    DbTaskHandle,
)
from gramcred.presentation.design_system.event_bus import AppEventBus, ForecastCreated
from gramcred.presentation.design_system.formatters import (
    format_currency,
    format_datetime_human,
)
from gramcred.presentation.design_system.icons import svg_icon
from gramcred.presentation.design_system.task_runner import (
    TaskCancelledError,
    TaskHandle,
    TaskRunner,
)
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)

if TYPE_CHECKING:
    from gramcred.application.pipeline_service import FeatureDatasetInputs
    from gramcred.domain.entities.forecasting import ForecastPoint, ForecastRun
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.domain.entities.pipeline import FeatureDataset
    from gramcred.presentation.services import AppServices

_PERIOD_COUNT_RE = re.compile(r"trained on\s+(\d+)\s+monthly period", re.IGNORECASE)


def _short_month(ym: str) -> str:
    try:
        return date.fromisoformat(f"{ym}-01").strftime("%b %y")
    except ValueError:
        return ym


def _extract_trained_periods(note: str) -> int | None:
    match = _PERIOD_COUNT_RE.search(note)
    return int(match.group(1)) if match else None


def _is_stale_note(note: str) -> bool:
    return "stale" in note.lower()


def _resolve_enterprise_currency(
    services: AppServices,
    actor: AuthenticatedContext,
    enterprise_id: str,
) -> str:
    """Resolve active currency from enterprise accounts, defaulting to INR."""
    try:
        accounts = services.financials.list_accounts(actor, enterprise_id)
    except AuthorizationError:
        return "INR"
    if accounts:
        code = (accounts[0].currency or "").strip().upper()
        if code:
            return code
    return "INR"


class ForecastingPage(QWidget):
    """Advisory cash-flow forecasting workspace backed by ForecastingService."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._db_executor: DbExecutor | None = None
        self._task_runner: TaskRunner | None = None
        self._event_bus: AppEventBus | None = None
        self._runs: list[ForecastRun] = []
        self._active_currency: str = "INR"
        self._enterprise_names: dict[str, str] = {}
        self._palette: ColorPalette = LIGHT_PALETTE
        self._run_generation: int = 0
        self._active_db_handle: DbTaskHandle | None = None
        self._active_task_handle: TaskHandle | None = None
        self._active_cancel_event: threading.Event | None = None
        self._is_running: bool = False
        self._setup_ui()
        self.apply_theme(self._palette)

    @property
    def is_running(self) -> bool:
        """True while an asynchronous forecast job is active."""
        return self._is_running

    def set_db_executor(self, executor: DbExecutor | None) -> None:
        """Attach the application's single-lane SQLite executor."""
        self._db_executor = executor

    def set_task_runner(self, runner: TaskRunner | None) -> None:
        """Attach the bounded non-SQLite compute TaskRunner."""
        self._task_runner = runner

    def set_event_bus(self, event_bus: AppEventBus | None) -> None:
        """Attach the typed AppEventBus for post-persistence ForecastCreated events."""
        self._event_bus = event_bus

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        self._services = services
        self._actor = actor
        self.refresh()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Repaint icons, banners, cards, chart, and table with zero SQL queries."""
        self._palette = palette
        self._refresh_btn.setIcon(svg_icon("refresh", palette.text_primary.hex(), size=15))
        self._cancel_btn.setIcon(svg_icon("close", palette.text_primary.hex(), size=14))
        self._empty.apply_theme(palette)
        self._advisory_banner.apply_theme(palette)
        self._status_banner.apply_theme(palette)
        self._quality_banner.apply_theme(palette)
        self._currency_badge.apply_theme(palette)
        self._container.apply_theme(palette)
        for card in self._kpi_cards.values():
            card.apply_theme(palette)
        self._band_chart.apply_theme(palette)
        self._table.apply_theme(palette)

    def _build_table_columns(self) -> list[ColumnDef[ForecastPoint]]:
        return [
            ColumnDef(
                key="period",
                header="Period",
                display=lambda pt: _short_month(pt.period),
                sort_value=lambda pt: pt.period,
                stretch=True,
            ),
            ColumnDef(
                key="lower",
                header="Lower Bound",
                display=lambda pt: format_currency(pt.lower_bound_minor, self._active_currency),
                sort_value=lambda pt: pt.lower_bound_minor,
                alignment=Qt.AlignmentFlag.AlignRight,
                tabular_numerals=True,
            ),
            ColumnDef(
                key="estimate",
                header="Point Estimate",
                display=lambda pt: format_currency(pt.point_estimate_minor, self._active_currency),
                sort_value=lambda pt: pt.point_estimate_minor,
                alignment=Qt.AlignmentFlag.AlignRight,
                tabular_numerals=True,
            ),
            ColumnDef(
                key="upper",
                header="Upper Bound",
                display=lambda pt: format_currency(pt.upper_bound_minor, self._active_currency),
                sort_value=lambda pt: pt.upper_bound_minor,
                alignment=Qt.AlignmentFlag.AlignRight,
                tabular_numerals=True,
            ),
            ColumnDef(
                key="width",
                header="Band Width",
                display=lambda pt: format_currency(
                    pt.upper_bound_minor - pt.lower_bound_minor, self._active_currency
                ),
                sort_value=lambda pt: pt.upper_bound_minor - pt.lower_bound_minor,
                alignment=Qt.AlignmentFlag.AlignRight,
                tabular_numerals=True,
            ),
        ]

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self._container = PageContainer(scrollable=True, spacing=SPACING.md)

        header = PageHeader(
            eyebrow="Intelligence",
            title="Forecasting",
            subtitle="Advisory cash-flow projections with uncertainty intervals and model provenance",
        )
        self._horizon_combo = QComboBox()
        self._horizon_combo.setMinimumWidth(138)
        self._horizon_combo.setAccessibleName("Forecast horizon")
        for months in (3, 6, 12):
            self._horizon_combo.addItem(f"{months}-Month Horizon", months)
        header.add_action(self._horizon_combo)

        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setIconSize(QSize(15, 15))
        self._refresh_btn.setAccessibleName("Refresh forecasts")
        self._refresh_btn.clicked.connect(self.refresh)
        header.add_action(self._refresh_btn)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setObjectName("SecondaryButton")
        self._cancel_btn.setIconSize(QSize(14, 14))
        self._cancel_btn.setAccessibleName("Cancel running forecast")
        self._cancel_btn.clicked.connect(self._cancel_active_run)
        self._cancel_btn.hide()
        header.add_action(self._cancel_btn)

        self._run_btn = QPushButton("Run Forecast")
        self._run_btn.setObjectName("PrimaryButton")
        self._run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._run_btn.setAccessibleName("Run forecast")
        self._run_btn.clicked.connect(self._run_forecast)
        header.add_action(self._run_btn)
        self._container.add_widget(header)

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
        self._enterprise_combo.setAccessibleName("Select enterprise for forecasting")
        self._enterprise_combo.currentIndexChanged.connect(self._load_runs)
        filter_row.addWidget(self._enterprise_combo, 1)
        self._meta_label = QLabel("")
        self._meta_label.setObjectName("MutedLabel")
        self._meta_label.setWordWrap(True)
        filter_row.addWidget(self._meta_label, 2)
        self._container.add_widget(filter_card)

        self._status_banner = Banner("", tone="info")
        self._status_banner.hide()
        self._container.add_widget(self._status_banner)

        self._quality_banner = Banner("", tone="warning")
        self._quality_banner.hide()
        self._container.add_widget(self._quality_banner)

        self._advisory_banner = Banner(
            "Advisory baseline only: projections use the offline Moving Average model over "
            "versioned feature datasets derived from effective ledger transactions. Wide "
            "uncertainty bounds reflect historical volatility or limited history.",
            tone="info",
        )
        self._container.add_widget(self._advisory_banner)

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
        self._container.add_widget(self._empty, 1)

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

        # Bottom Row: Forecast Schedule DataTable (2) | Run History & Provenance (1)
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(SPACING.md)

        tbl_card = SectionCard(
            "Forecast Schedule",
            "Exact period-level bounds and point estimates",
        )
        self._currency_badge = StatusBadge("INR", tone="neutral")
        tbl_card.add_header_widget(self._currency_badge)

        self._table: DataTable[ForecastPoint] = DataTable(
            self._build_table_columns(),
            empty_icon="forecasting",
            empty_title="No forecast points",
            empty_message="This run does not contain horizon forecast points.",
            accessible_name="Forecast schedule table",
        )
        self._table.setMinimumHeight(220)
        tbl_card.body_layout.addWidget(self._table)
        bottom_row.addWidget(tbl_card, 2)

        hist_card = SectionCard(
            "Run History & Provenance",
            "Select a persisted run to compare",
        )
        self._history_list = QListWidget()
        self._history_list.setMinimumHeight(130)
        self._history_list.setAccessibleName("Forecast run history")
        self._history_list.currentRowChanged.connect(self._on_run_selected)
        hist_card.body_layout.addWidget(self._history_list)
        self._provenance_label = QLabel("")
        self._provenance_label.setObjectName("MutedLabel")
        self._provenance_label.setWordWrap(True)
        hist_card.body_layout.addWidget(self._provenance_label)
        bottom_row.addWidget(hist_card, 1)
        ws.addLayout(bottom_row)

        self._workspace.hide()
        self._container.add_widget(self._workspace)
        root.addWidget(self._container)

    def _set_running_state(self, running: bool, message: str = "") -> None:
        self._is_running = running
        self._run_btn.setEnabled(
            (not running) and self._services is not None and self._actor is not None
        )
        self._refresh_btn.setEnabled(not running)
        self._cancel_btn.setVisible(running)
        if running:
            self._status_banner.set_tone("info", message or "Generating forecast from ledger data...")
            self._status_banner.show()

    def _show_status(self, tone: str, message: str) -> None:
        self._status_banner.set_tone(tone, message)
        self._status_banner.show()

    def _cancel_active_run(self) -> None:
        if not self._is_running:
            return
        self._run_generation += 1
        if self._active_cancel_event is not None:
            self._active_cancel_event.set()
            self._active_cancel_event = None
        if self._active_db_handle is not None:
            self._active_db_handle.cancel()
            self._active_db_handle = None
        if self._active_task_handle is not None:
            self._active_task_handle.cancel()
            self._active_task_handle = None
        self._set_running_state(False)
        self._show_status("neutral", "Forecast run cancelled. Existing persisted runs are unchanged.")

    def _clear_active_handles(self) -> None:
        self._active_db_handle = None
        self._active_task_handle = None
        self._active_cancel_event = None

    def closeEvent(self, event: object) -> None:  # noqa: N802
        self._cancel_active_run()
        super().closeEvent(event)  # type: ignore[arg-type]

    def refresh(self) -> None:
        current = str(self._enterprise_combo.currentData() or "")
        self._enterprise_combo.blockSignals(True)
        self._enterprise_combo.clear()
        self._enterprise_names.clear()
        has_ctx = self._services is not None and self._actor is not None
        self._run_btn.setEnabled(has_ctx and not self._is_running)
        if has_ctx and self._services is not None and self._actor is not None:
            try:
                ents = self._services.enterprises.list_enterprises(self._actor, limit=500)
            except AuthorizationError as exc:
                ents = []
                self._show_status("danger", f"Enterprise access restricted: {exc}")
            sel_idx = 0
            for idx, ent in enumerate(ents):
                self._enterprise_names[ent.id] = ent.name
                self._enterprise_combo.addItem(f"{ent.code} — {ent.name}", ent.id)
                if ent.id == current:
                    sel_idx = idx
            self._enterprise_combo.setCurrentIndex(sel_idx)
        self._enterprise_combo.blockSignals(False)
        self._load_runs()

    def _load_runs(self) -> None:
        self._quality_banner.hide()
        if self._services is None or self._actor is None:
            self._runs = []
            self._workspace.hide()
            self._empty.show()
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            self._runs = []
            self._meta_label.setText("")
            self._table.set_rows(())
            self._workspace.hide()
            self._empty.show()
            return

        try:
            self._runs = self._services.forecasting.list_runs(self._actor, ent_id, limit=20)
        except AuthorizationError as exc:
            self._runs = []
            self._meta_label.setText(f"Permission denied: {exc}")
            self._show_status("danger", f"Forecast read access restricted: {exc}")
            self._run_btn.setEnabled(False)
            self._empty.set_content(
                "Forecast access restricted",
                "Your role does not include permission to view or generate forecasts for this enterprise.",
                show_action=False,
            )
            self._table.set_rows(())
            self._workspace.hide()
            self._empty.show()
            return
        except Exception as exc:
            self._runs = []
            self._meta_label.setText("Unable to load forecasts.")
            self._show_status("danger", f"Database error loading forecasts: {exc}")
            self._empty.set_content(
                "Unable to load forecasts",
                "A database error occurred while loading forecast history. Try refreshing.",
                show_action=False,
            )
            self._table.set_rows(())
            self._workspace.hide()
            self._empty.show()
            return

        self._run_btn.setEnabled(not self._is_running)
        self._empty.set_content(
            "No forecasts yet",
            (
                "Select an enterprise with recorded transactions and run a baseline forecast "
                "to inspect projected cash flow and uncertainty bounds."
            ),
            show_action=True,
        )
        if not self._runs:
            self._meta_label.setText("No persisted forecast runs for this enterprise.")
            self._table.set_rows(())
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
            item.setToolTip(
                f"Model: {run.model_name} v{run.model_version}\nSHA: {run.dataset_sha256[:16]}"
            )
            self._history_list.addItem(item)
        self._history_list.setCurrentRow(0)
        self._history_list.blockSignals(False)
        self._display_run(self._runs[0], ent_id)

    def _on_run_selected(self, row: int) -> None:
        ent_id = self._enterprise_combo.currentData()
        if isinstance(ent_id, str) and 0 <= row < len(self._runs):
            self._display_run(self._runs[row], ent_id)

    def _update_quality_banner(self, run: ForecastRun) -> None:
        warnings: list[str] = []
        trained_periods = _extract_trained_periods(run.data_quality_note)
        if run.metrics is None or (trained_periods is not None and trained_periods < 3):
            if trained_periods is not None:
                warnings.append(
                    f"Limited history ({trained_periods} monthly period(s)): "
                    "backtest metrics require at least 3 monthly periods. Treat projections as exploratory."
                )
            else:
                warnings.append(
                    "Limited history: backtest metrics require at least 3 monthly periods. "
                    "Treat projections as exploratory."
                )
        if _is_stale_note(run.data_quality_note):
            warnings.append(
                "Stale external data: feature dataset inputs were flagged stale during generation. "
                "Refresh source observations before relying on these bounds."
            )
        if warnings:
            self._quality_banner.set_tone("warning", "  ".join(warnings))
            self._quality_banner.show()
        else:
            self._quality_banner.hide()

    def _display_run(self, run: ForecastRun, enterprise_id: str) -> None:
        assert self._services is not None and self._actor is not None
        currency = _resolve_enterprise_currency(self._services, self._actor, enterprise_id)
        self._active_currency = currency
        self._currency_badge.set_tone("neutral", currency)

        self._meta_label.setText(
            f"Model: {run.model_name} v{run.model_version} · {run.data_quality_note}"
        )
        self._update_quality_banner(run)

        self._kpi_cards["horizon"].set_value(
            f"{run.horizon_months} Months",
            hint=format_datetime_human(run.created_at, include_time=False),
        )
        if run.points:
            first = run.points[0]
            self._kpi_cards["next_est"].set_financial_value(
                first.point_estimate_minor,
                currency,
                hint=f"Period: {_short_month(first.period)}",
            )
        else:
            self._kpi_cards["next_est"].set_value("-", hint="No points generated")

        if run.metrics is not None:
            mape_txt = (
                f"MAPE: {run.metrics.mape_pct:.1f}%"
                if run.metrics.mape_pct is not None
                else "MAPE: N/A (zero actuals)"
            )
            self._kpi_cards["mae"].set_value(
                format_currency(round(run.metrics.mae_minor), currency),
                hint=f"{run.metrics.eval_periods} holdout period(s)",
            )
            self._kpi_cards["rmse"].set_value(
                format_currency(round(run.metrics.rmse_minor), currency),
                hint=mape_txt,
            )
        else:
            self._kpi_cards["mae"].set_value("N/A", hint="Insufficient history for backtest")
            self._kpi_cards["rmse"].set_value("N/A", hint="Need ≥ 3 monthly periods")

        self._provenance_label.setText(
            f"Currency: {currency}\n"
            f"Dataset SHA-256: {run.dataset_sha256[:16]}...\n"
            f"Methodology: {run.model_name} v{run.model_version}\n"
            f"Note: {run.data_quality_note}"
        )

        # Populate DataTable (displays using self._active_currency)
        self._table.set_rows(run.points)

        # Exact SQL monthly historical actuals (replaces legacy limit=5000 Python loop)
        hist_months: list[str] = []
        actual_pts: list[tuple[int, int]] = []
        try:
            buckets = self._services.financials.get_monthly_flows(
                self._actor,
                enterprise_id,
                currency=currency,
                max_months=12,
            )
            for idx, bucket in enumerate(buckets):
                hist_months.append(bucket.period)
                actual_pts.append((idx, bucket.income_minor - bucket.expense_minor))
        except AuthorizationError:
            hist_months = []
            actual_pts = []

        labels = [_short_month(m) for m in hist_months]
        offset = len(hist_months)
        fcst_pts = []
        for step_idx, pt in enumerate(run.points):
            labels.append(_short_month(pt.period))
            fcst_pts.append(
                (offset + step_idx, pt.lower_bound_minor, pt.point_estimate_minor, pt.upper_bound_minor)
            )
        self._band_chart.set_data(labels, actual_pts, fcst_pts, currency=currency)

    def _run_forecast(self) -> None:
        if self._services is None or self._actor is None or self._is_running:
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            self._show_status("warning", "Select an enterprise before running a forecast.")
            return
        horizon = int(self._horizon_combo.currentData() or 3)
        services = self._services
        actor = self._actor
        ent_label = self._enterprise_names.get(ent_id, ent_id)

        if self._db_executor is None or self._task_runner is None:
            try:
                inputs = services.pipeline.load_feature_inputs(
                    enterprise_id=ent_id,
                    location_key="default",
                    commodity="general",
                    start_date="2020-01-01",
                    end_date=date.today().isoformat(),
                )
                services.forecasting.require_run_permission(actor)
                dataset = services.pipeline.compute_feature_dataset(inputs)
                run = services.forecasting.compute_forecast_run(
                    actor,
                    enterprise_id=ent_id,
                    dataset=dataset,
                    horizon_months=horizon,
                )
                services.pipeline.save_feature_dataset(dataset)
                saved = services.forecasting.save_forecast_run(actor, run)
                self._on_run_completed(ent_id, ent_label, saved)
            except (ValueError, AuthorizationError) as exc:
                self._show_status("danger", f"Forecast error: {exc}")
            except Exception as exc:
                self._show_status("danger", f"Unexpected forecast failure: {exc}")
            return

        # Strict 3-lane execution:
        #   Stage 1 [DbExecutor] : permission check + SQLite reads -> immutable DTO
        #   Stage 2 [TaskRunner] : pure CPU dataset build + model/backtest (DbExecutor FREE)
        #   Stage 3 [DbExecutor] : persist dataset + forecast run + audit record
        db_executor = self._db_executor
        task_runner = self._task_runner
        self._run_generation += 1
        gen = self._run_generation
        cancel_event = threading.Event()
        self._active_cancel_event = cancel_event
        page_ref = weakref.ref(self)
        self._set_running_state(
            True,
            f"Loading ledger inputs for {ent_label}...",
        )

        def _is_stale() -> bool:
            pg = page_ref()
            return pg is None or gen != pg._run_generation or cancel_event.is_set()

        def _fail(exc: Exception) -> None:
            pg = page_ref()
            if pg is None or gen != pg._run_generation or cancel_event.is_set():
                return
            pg._clear_active_handles()
            pg._set_running_state(False)
            pg._show_status("danger", f"Forecast failed: {exc}")

        def _stage1_load() -> FeatureDatasetInputs:
            if cancel_event.is_set():
                raise DbTaskCancelledError("Cancelled before loading forecast inputs")
            services.forecasting.require_run_permission(actor)
            return services.pipeline.load_feature_inputs(
                enterprise_id=ent_id,
                location_key="default",
                commodity="general",
                start_date="2020-01-01",
                end_date=date.today().isoformat(),
            )

        def _on_stage3_success(saved_run: ForecastRun) -> None:
            pg = page_ref()
            if pg is None or gen != pg._run_generation or cancel_event.is_set():
                return
            pg._clear_active_handles()
            pg._set_running_state(False)
            pg._on_run_completed(ent_id, ent_label, saved_run)

        def _on_stage2_success(computed: tuple[FeatureDataset, ForecastRun]) -> None:
            if _is_stale():
                return
            pg = page_ref()
            if pg is None:
                return
            pg._active_task_handle = None
            dataset, computed_run = computed
            pg._set_running_state(True, f"Saving {horizon}-month forecast for {ent_label}...")

            def _stage3_persist() -> ForecastRun:
                if cancel_event.is_set():
                    raise DbTaskCancelledError("Cancelled before forecast persistence")
                services.pipeline.save_feature_dataset(dataset)
                return services.forecasting.save_forecast_run(actor, computed_run)

            persist_handle = db_executor.submit(
                "forecast_persist",
                _stage3_persist,
                on_success=_on_stage3_success,
                on_error=_fail,
                supersede_previous=True,
            )
            if persist_handle is None:
                pg._clear_active_handles()
                pg._set_running_state(False)
                pg._show_status("warning", "Database executor is unavailable or shutting down.")
            else:
                pg._active_db_handle = persist_handle

        def _on_stage1_success(inputs: FeatureDatasetInputs) -> None:
            if _is_stale():
                return
            pg = page_ref()
            if pg is None:
                return
            pg._active_db_handle = None
            pg._set_running_state(
                True, f"Computing {horizon}-month forecast for {ent_label}..."
            )

            def _stage2_compute(
                task_cancel: threading.Event,
                report_progress: object,
            ) -> tuple[FeatureDataset, ForecastRun]:
                del report_progress
                if cancel_event.is_set() or task_cancel.is_set():
                    raise TaskCancelledError("Cancelled before feature computation")
                dataset = services.pipeline.compute_feature_dataset(inputs)
                if cancel_event.is_set() or task_cancel.is_set():
                    raise TaskCancelledError("Cancelled before forecast model execution")
                run = services.forecasting.compute_forecast_run(
                    actor,
                    enterprise_id=ent_id,
                    dataset=dataset,
                    horizon_months=horizon,
                )
                return (dataset, run)

            task_handle = task_runner.submit(
                "forecast_compute",
                _stage2_compute,
                on_success=_on_stage2_success,
                on_error=_fail,
                dedupe_mode="cancel_previous",
            )
            if task_handle is None:
                pg._clear_active_handles()
                pg._set_running_state(False)
                pg._show_status("warning", "Compute runner is unavailable or shutting down.")
            else:
                pg._active_task_handle = task_handle

        load_handle = db_executor.submit(
            "forecast_load",
            _stage1_load,
            on_success=_on_stage1_success,
            on_error=_fail,
            supersede_previous=True,
        )
        if load_handle is None:
            self._clear_active_handles()
            self._set_running_state(False)
            self._show_status("warning", "Database executor is unavailable or shutting down.")
        else:
            self._active_db_handle = load_handle

    def _on_run_completed(self, ent_id: str, ent_label: str, run: ForecastRun) -> None:
        if self._event_bus is not None:
            self._event_bus.publish(ForecastCreated(enterprise_id=ent_id, run_id=run.id))
        if self._enterprise_combo.currentData() == ent_id:
            self._load_runs()
            self._show_status(
                "success",
                f"Saved {run.horizon_months}-month forecast for {ent_label}.",
            )
        else:
            self._show_status(
                "success",
                f"Saved {run.horizon_months}-month forecast for {ent_label} (background enterprise).",
            )
