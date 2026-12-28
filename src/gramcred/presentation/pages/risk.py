"""Risk Management page — Calm Precision Fintech explainable risk intelligence.

Clearly distinguishes actual financial facts, calculated deterministic risk
indicators, and advisory assessments (human review required). Uses batched
repository reads (zero N+1), authoritative RiskThresholds from RiskService,
grayscale-safe SVG icon + text indicators, and async DbExecutor execution.
"""

from __future__ import annotations

import threading
import weakref
from dataclasses import dataclass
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
from gramcred.domain.entities.risk import (
    RiskAssessment,
    RiskFactor,
    RiskLevel,
    RiskThresholds,
)
from gramcred.presentation.design_system.charts import RiskDonutChart
from gramcred.presentation.design_system.components.data_table import ColumnDef, DataTable
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_container import PageContainer
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.risk_badge import RiskBadge
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    KpiCard,
    RiskGaugeBar,
    SectionCard,
)
from gramcred.presentation.design_system.db_executor import (
    DbExecutor,
    DbTaskCancelledError,
    DbTaskHandle,
)
from gramcred.presentation.design_system.event_bus import (
    AppEventBus,
    RiskAssessmentCompleted,
)
from gramcred.presentation.design_system.formatters import (
    format_currency,
    format_datetime_human,
    format_evidence_text,
)
from gramcred.presentation.design_system.icons import render_icon_pixmap, svg_icon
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
    from PySide6.QtGui import QIcon

    from gramcred.application.pipeline_service import FeatureDatasetInputs
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.domain.entities.pipeline import FeatureDataset
    from gramcred.presentation.services import AppServices


@dataclass(frozen=True)
class _PortfolioRow:
    """Immutable cached portfolio risk snapshot (zero SQL on filter/theme)."""

    enterprise_id: str
    enterprise_name: str
    score: int
    level: str  # "low" | "medium" | "high" | "unassessed" | "restricted"
    net_cash_flow_minor: int | None
    outstanding_loan_minor: int | None
    currency: str
    financials_restricted: bool = False


def _band_icon(level: str, palette: ColorPalette) -> QIcon:
    if level == RiskLevel.HIGH.value:
        return svg_icon("risk", palette.risk_high.hex(), size=14)
    if level == RiskLevel.MEDIUM.value:
        return svg_icon("alert", palette.risk_medium.hex(), size=14)
    if level == RiskLevel.LOW.value:
        return svg_icon("shield_check", palette.risk_low.hex(), size=14)
    return svg_icon("info", palette.text_secondary.hex(), size=14)


def _band_fg(level: str, palette: ColorPalette) -> str:
    if level == RiskLevel.HIGH.value:
        return palette.risk_high.hex()
    if level == RiskLevel.MEDIUM.value:
        return palette.risk_medium.hex()
    if level == RiskLevel.LOW.value:
        return palette.risk_low.hex()
    return palette.text_secondary.hex()


def _band_label(level: str) -> str:
    return {
        RiskLevel.HIGH.value: "High",
        RiskLevel.MEDIUM.value: "Medium",
        RiskLevel.LOW.value: "Low",
        "restricted": "Restricted",
    }.get(level, "Unassessed")


class RiskPage(QWidget):
    """Explainable deterministic risk scoring & portfolio risk workspace."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._db_executor: DbExecutor | None = None
        self._task_runner: TaskRunner | None = None
        self._event_bus: AppEventBus | None = None
        self._assessments: list[RiskAssessment] = []
        self._portfolio_rows: list[_PortfolioRow] = []
        self._portfolio_restricted: bool = False
        self._enterprise_names: dict[str, str] = {}
        self._portfolio_counts: tuple[int, int, int, int] = (0, 0, 0, 0)  # total, low, med, high
        self._palette: ColorPalette = LIGHT_PALETTE
        self._run_generation: int = 0
        self._active_db_handle: DbTaskHandle | None = None
        self._active_task_handle: TaskHandle | None = None
        self._active_cancel_event: threading.Event | None = None
        self._is_running: bool = False
        self._syncing_selection: bool = False
        self._setup_ui()
        self.apply_theme(self._palette)

    @property
    def is_running(self) -> bool:
        """True while an asynchronous risk assessment is running."""
        return self._is_running

    def set_db_executor(self, executor: DbExecutor | None) -> None:
        """Attach the application's single-lane SQLite executor."""
        self._db_executor = executor

    def set_task_runner(self, runner: TaskRunner | None) -> None:
        """Attach the bounded non-SQLite compute TaskRunner."""
        self._task_runner = runner

    def set_event_bus(self, event_bus: AppEventBus | None) -> None:
        """Attach the typed AppEventBus for post-commit RiskAssessmentCompleted events."""
        self._event_bus = event_bus

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        self._services = services
        self._actor = actor
        self.refresh()

    def _current_thresholds(self) -> RiskThresholds:
        if self._services is not None:
            return self._services.risk.thresholds
        return RiskThresholds()

    def _refresh_threshold_legend(self) -> None:
        th = self._current_thresholds()
        p = self._palette
        med_min = max(0, int(th.medium_score_min))
        high_min = max(med_min, int(th.high_score_min))
        low_max = max(0, med_min - 1)
        med_max = max(med_min, high_min - 1)

        self._legend_low_icon.setPixmap(render_icon_pixmap("shield_check", p.risk_low.hex(), size=14))
        self._legend_low_lbl.setText(f"Low: 0\u2013{low_max}")
        self._legend_med_icon.setPixmap(render_icon_pixmap("alert", p.risk_medium.hex(), size=14))
        self._legend_med_lbl.setText(f"Medium: {med_min}\u2013{med_max}")
        self._legend_high_icon.setPixmap(render_icon_pixmap("risk", p.risk_high.hex(), size=14))
        self._legend_high_lbl.setText(f"High: {high_min}\u2013100")

        dti_pct = round(th.max_debt_to_income_ratio * 100)
        pos_pct = round(th.min_positive_months_ratio * 100)
        self._legend_rules_lbl.setText(
            f"Rule triggers: Debt/Income > {dti_pct}% \u00b7 Positive months < {pos_pct}%"
        )

    def apply_theme(self, palette: ColorPalette) -> None:
        """Repaint icons, banners, legend, charts, gauge, and tables with zero SQL queries."""
        self._palette = palette
        self._refresh_btn.setIcon(svg_icon("refresh", palette.text_primary.hex(), size=15))
        self._cancel_btn.setIcon(svg_icon("close", palette.text_primary.hex(), size=14))
        self._empty.apply_theme(palette)
        self._notice_banner.apply_theme(palette)
        self._status_banner.apply_theme(palette)
        self._portfolio_banner.apply_theme(palette)
        self._badge.apply_theme(palette)
        self._container.apply_theme(palette)
        for card in self._kpi_cards.values():
            card.apply_theme(palette)
        self._risk_chart.apply_theme(palette)
        self._gauge.apply_theme(palette)
        self._comp_table.apply_theme(palette)
        self._factors_table.apply_theme(palette)
        self._refresh_threshold_legend()

    def _build_comp_columns(self) -> list[ColumnDef[_PortfolioRow]]:
        return [
            ColumnDef(
                key="enterprise",
                header="Enterprise",
                display=lambda r: r.enterprise_name,
                sort_value=lambda r: r.enterprise_name.lower(),
                stretch=True,
            ),
            ColumnDef(
                key="score",
                header="Score",
                display=lambda r: f"{r.score}/100",
                sort_value=lambda r: r.score,
                alignment=Qt.AlignmentFlag.AlignCenter,
                tabular_numerals=True,
            ),
            ColumnDef(
                key="band",
                header="Band",
                display=lambda r: _band_label(r.level),
                sort_value=lambda r: {"high": 3, "medium": 2, "low": 1}.get(r.level, 0),
                icon=lambda r, p: _band_icon(r.level, p),
                foreground=lambda r, p: _band_fg(r.level, p),
                tooltip=lambda r: f"{_band_label(r.level)} risk ({r.score}/100)",
            ),
            ColumnDef(
                key="net_cash_flow",
                header="Net Cash Flow",
                display=lambda r: (
                    "Restricted"
                    if r.financials_restricted
                    else (
                        format_currency(r.net_cash_flow_minor, r.currency)
                        if r.net_cash_flow_minor is not None
                        else "\u2014"
                    )
                ),
                sort_value=lambda r: r.net_cash_flow_minor,
                alignment=Qt.AlignmentFlag.AlignRight,
                tabular_numerals=True,
            ),
            ColumnDef(
                key="outstanding_loan",
                header="Outstanding Loan",
                display=lambda r: (
                    "Restricted"
                    if r.financials_restricted
                    else (
                        format_currency(r.outstanding_loan_minor, r.currency)
                        if r.outstanding_loan_minor is not None
                        else "\u2014"
                    )
                ),
                sort_value=lambda r: r.outstanding_loan_minor,
                alignment=Qt.AlignmentFlag.AlignRight,
                tabular_numerals=True,
            ),
        ]

    def _build_factor_columns(self) -> list[ColumnDef[RiskFactor]]:
        return [
            ColumnDef(
                key="code",
                header="Rule Code",
                display=lambda f: f.code,
                sort_value=lambda f: f.code,
            ),
            ColumnDef(
                key="label",
                header="Factor",
                display=lambda f: f.label,
                sort_value=lambda f: f.label.lower(),
            ),
            ColumnDef(
                key="points",
                header="Points",
                display=lambda f: f"+{f.points}",
                sort_value=lambda f: f.points,
                alignment=Qt.AlignmentFlag.AlignCenter,
                tabular_numerals=True,
            ),
            ColumnDef(
                key="source",
                header="Source",
                display=lambda f: f.source.title(),
                sort_value=lambda f: f.source.lower(),
            ),
            ColumnDef(
                key="evidence",
                header="Observed Evidence",
                display=lambda f: format_evidence_text(f.evidence),
                sort_value=lambda f: f.evidence.lower(),
                stretch=True,
            ),
        ]

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self._container = PageContainer(scrollable=True, spacing=SPACING.md)

        header = PageHeader(
            eyebrow="Intelligence",
            title="Risk Management",
            subtitle="Deterministic rule-based risk factors, underlying financial facts, and advisory guidance",
        )
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setIconSize(QSize(15, 15))
        self._refresh_btn.setAccessibleName("Refresh risk assessments")
        self._refresh_btn.clicked.connect(self.refresh)
        header.add_action(self._refresh_btn)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setObjectName("SecondaryButton")
        self._cancel_btn.setIconSize(QSize(14, 14))
        self._cancel_btn.setAccessibleName("Cancel running risk assessment")
        self._cancel_btn.clicked.connect(self._cancel_active_run)
        self._cancel_btn.hide()
        header.add_action(self._cancel_btn)

        self._assess_btn = QPushButton("Run Risk Assessment")
        self._assess_btn.setObjectName("PrimaryButton")
        self._assess_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._assess_btn.setAccessibleName("Run risk assessment")
        self._assess_btn.clicked.connect(self._run_assessment)
        header.add_action(self._assess_btn)
        self._container.add_widget(header)

        # Portfolio Risk KPIs
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._kpi_cards: dict[str, KpiCard] = {
            "assessed": KpiCard("Assessed", "0", icon_name="enterprises", accent_tone="primary"),
            "low": KpiCard("Low Risk", "0", icon_name="shield_check", accent_tone="success"),
            "medium": KpiCard("Medium Risk", "0", icon_name="alert", accent_tone="warning"),
            "high": KpiCard("High Risk", "0", icon_name="risk", accent_tone="danger"),
        }
        for card in self._kpi_cards.values():
            kpi_row.addWidget(card)
        self._container.add_layout(kpi_row)

        self._status_banner = Banner("", tone="info")
        self._status_banner.hide()
        self._container.add_widget(self._status_banner)

        self._notice_banner = Banner(
            "Advisory decision support only: observed financial facts feed deterministic "
            "rules to produce risk indicators. Risk classifications are never automated lending "
            "decisions and always require qualified human review.",
            tone="warning",
        )
        self._container.add_widget(self._notice_banner)

        # Dynamic Risk Thresholds Legend (grayscale-safe icons + authoritative live values)
        legend_card = QFrame()
        legend_card.setObjectName("SectionCard")
        legend_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        legend_card.setAccessibleName("Risk classification thresholds legend")
        legend_row = QHBoxLayout(legend_card)
        legend_row.setContentsMargins(SPACING.md, SPACING.xs, SPACING.md, SPACING.xs)
        legend_row.setSpacing(SPACING.md)

        legend_title = QLabel("Thresholds:")
        legend_title.setObjectName("SecondaryLabel")
        legend_row.addWidget(legend_title)

        self._legend_low_icon, self._legend_low_lbl = self._make_legend_chip(legend_row)
        self._legend_med_icon, self._legend_med_lbl = self._make_legend_chip(legend_row)
        self._legend_high_icon, self._legend_high_lbl = self._make_legend_chip(legend_row)

        legend_row.addStretch()
        self._legend_rules_lbl = QLabel("")
        self._legend_rules_lbl.setObjectName("MutedLabel")
        self._legend_rules_lbl.setWordWrap(True)
        legend_row.addWidget(self._legend_rules_lbl)
        self._container.add_widget(legend_card)

        self._portfolio_banner = Banner("", tone="info")
        self._portfolio_banner.hide()
        self._container.add_widget(self._portfolio_banner)

        # Row: Risk Distribution Donut (1) | Enterprise Risk Comparison (2)
        overview_row = QHBoxLayout()
        overview_row.setSpacing(SPACING.md)

        dist_card = SectionCard("Risk Distribution", "Portfolio band breakdown")
        self._risk_chart = RiskDonutChart()
        self._risk_chart.setMinimumHeight(210)
        dist_card.body_layout.addWidget(self._risk_chart)
        overview_row.addWidget(dist_card, 1)

        comp_card = SectionCard(
            "Enterprise Risk Comparison",
            "Select a row to inspect detailed rule evidence below",
        )
        self._band_filter = QComboBox()
        self._band_filter.setAccessibleName("Filter comparison by risk band")
        self._band_filter.addItem("All Risk Bands", "")
        self._band_filter.addItem("High Risk", RiskLevel.HIGH.value)
        self._band_filter.addItem("Medium Risk", RiskLevel.MEDIUM.value)
        self._band_filter.addItem("Low Risk", RiskLevel.LOW.value)
        self._band_filter.currentIndexChanged.connect(self._apply_band_filter)
        comp_card.add_header_widget(self._band_filter)

        self._comp_table: DataTable[_PortfolioRow] = DataTable(
            self._build_comp_columns(),
            empty_icon="risk",
            empty_title="No assessed enterprises match",
            empty_message="Run a risk assessment or clear the band filter to view enterprises.",
            accessible_name="Enterprise risk comparison table",
        )
        self._comp_table.setMinimumHeight(210)
        self._comp_table.selection_changed.connect(self._on_comp_row_selected)
        self._comp_table.row_activated.connect(self._on_comp_row_selected)
        comp_card.body_layout.addWidget(self._comp_table)
        overview_row.addWidget(comp_card, 2)
        self._container.add_layout(overview_row)

        # Selected Enterprise Deep-Dive Card (scopes EmptyState cleanly inside the section)
        inspector_card = SectionCard(
            "Selected Enterprise Inspection",
            "Individual score breakdown, triggered rule evidence, and assessment history",
        )
        selector_row = QHBoxLayout()
        selector_row.setSpacing(SPACING.sm)
        selector_row.addWidget(QLabel("Inspect Enterprise:"))
        self._enterprise_combo = QComboBox()
        self._enterprise_combo.setMinimumWidth(280)
        self._enterprise_combo.setAccessibleName("Inspect enterprise risk details")
        self._enterprise_combo.currentIndexChanged.connect(self._on_combo_changed)
        selector_row.addWidget(self._enterprise_combo, 1)
        self._badge = RiskBadge(None, show_suffix=True)
        selector_row.addWidget(self._badge)
        inspector_card.body_layout.addLayout(selector_row)

        self._empty = EmptyState(
            icon_char="risk",
            title="No risk assessment for this enterprise",
            message=(
                "Run a deterministic risk assessment to inspect rule factors, "
                "observed financial evidence, and advisory recommendations."
            ),
            action_label="Run Risk Assessment",
        )
        self._empty.action_requested.connect(self._run_assessment)
        inspector_card.body_layout.addWidget(self._empty)

        self._detail_wrap = QWidget()
        dw = QVBoxLayout(self._detail_wrap)
        dw.setContentsMargins(0, 0, 0, 0)
        dw.setSpacing(SPACING.md)

        self._gauge = RiskGaugeBar()
        dw.addWidget(self._gauge)
        self._engine_meta = QLabel("")
        self._engine_meta.setObjectName("MutedLabel")
        self._engine_meta.setWordWrap(True)
        dw.addWidget(self._engine_meta)

        self._factors_table: DataTable[RiskFactor] = DataTable(
            self._build_factor_columns(),
            empty_icon="shield_check",
            empty_title="No risk rules triggered",
            empty_message="All evaluated deterministic checks remained within configured thresholds.",
            accessible_name="Triggered risk factors table",
        )
        self._factors_table.setMinimumHeight(185)
        dw.addWidget(self._factors_table)

        # Advisory Recommendations & History Row
        rec_row = QHBoxLayout()
        rec_row.setSpacing(SPACING.md)

        rec_card = SectionCard(
            "Advisory Assessments & Recommendations",
            "Non-binding guidance requiring human review",
        )
        self._recs_label = QLabel("")
        self._recs_label.setObjectName("SecondaryLabel")
        self._recs_label.setWordWrap(True)
        rec_card.body_layout.addWidget(self._recs_label)
        rec_row.addWidget(rec_card, 2)

        hist_card = SectionCard("Assessment History", "Previous runs for selected enterprise")
        self._history_list = QListWidget()
        self._history_list.setMinimumHeight(120)
        self._history_list.setAccessibleName("Enterprise risk assessment history")
        self._history_list.currentRowChanged.connect(self._on_history_selected)
        hist_card.body_layout.addWidget(self._history_list)
        rec_row.addWidget(hist_card, 1)
        dw.addLayout(rec_row)

        self._detail_wrap.hide()
        inspector_card.body_layout.addWidget(self._detail_wrap)
        self._container.add_widget(inspector_card)

        root.addWidget(self._container)

    @staticmethod
    def _make_legend_chip(parent_layout: QHBoxLayout) -> tuple[QLabel, QLabel]:
        icon_lbl = QLabel()
        icon_lbl.setFixedSize(16, 16)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text_lbl = QLabel("")
        text_lbl.setObjectName("SecondaryLabel")
        parent_layout.addWidget(icon_lbl)
        parent_layout.addWidget(text_lbl)
        return icon_lbl, text_lbl

    def _set_running_state(self, running: bool, message: str = "") -> None:
        self._is_running = running
        self._assess_btn.setEnabled(
            (not running) and self._services is not None and self._actor is not None
        )
        self._refresh_btn.setEnabled(not running)
        self._cancel_btn.setVisible(running)
        if running:
            self._status_banner.set_tone(
                "info", message or "Running deterministic risk assessment..."
            )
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
        self._show_status("neutral", "Risk assessment cancelled. Existing assessments are unchanged.")

    def _clear_active_handles(self) -> None:
        self._active_db_handle = None
        self._active_task_handle = None
        self._active_cancel_event = None

    def closeEvent(self, event: object) -> None:  # noqa: N802
        self._cancel_active_run()
        super().closeEvent(event)  # type: ignore[arg-type]

    def refresh(self) -> None:
        self._refresh_threshold_legend()
        current = str(self._enterprise_combo.currentData() or "")
        self._enterprise_combo.blockSignals(True)
        self._enterprise_combo.clear()
        self._enterprise_names.clear()
        has_ctx = self._services is not None and self._actor is not None
        self._assess_btn.setEnabled(has_ctx and not self._is_running)

        ents = []
        if has_ctx and self._services is not None and self._actor is not None:
            try:
                ents = self._services.enterprises.list_enterprises(self._actor, limit=500)
                self._portfolio_banner.hide()
            except AuthorizationError as exc:
                self._portfolio_banner.set_tone("danger", f"Enterprise access restricted: {exc}")
                self._portfolio_banner.show()
            except Exception as exc:
                self._portfolio_banner.set_tone("danger", f"Database error loading enterprises: {exc}")
                self._portfolio_banner.show()

            sel_idx = 0
            for idx, ent in enumerate(ents):
                self._enterprise_names[ent.id] = ent.name
                self._enterprise_combo.addItem(f"{ent.code} — {ent.name}", ent.id)
                if ent.id == current:
                    sel_idx = idx
            self._enterprise_combo.setCurrentIndex(sel_idx)
        self._enterprise_combo.blockSignals(False)

        self._populate_portfolio_overview(ents=ents)
        self._load_enterprise_risk()

    def _populate_portfolio_overview(self, *, ents: list | None = None) -> None:
        """Load portfolio overview using constant batched queries (zero N+1)."""
        if self._services is None or self._actor is None:
            self._portfolio_rows = []
            self._portfolio_counts = (0, 0, 0, 0)
            self._apply_band_filter()
            return

        if ents is None:
            try:
                ents = self._services.enterprises.list_enterprises(self._actor, limit=500)
            except AuthorizationError as exc:
                self._portfolio_banner.set_tone("danger", f"Enterprise access restricted: {exc}")
                self._portfolio_banner.show()
                return

        if not ents:
            self._portfolio_rows = []
            self._portfolio_counts = (0, 0, 0, 0)
            self._portfolio_banner.set_tone(
                "info", "No enterprises exist yet. Create an enterprise before running risk assessments."
            )
            self._portfolio_banner.show()
            self._kpi_cards["assessed"].set_value("0 / 0")
            self._kpi_cards["low"].set_value("0")
            self._kpi_cards["medium"].set_value("0")
            self._kpi_cards["high"].set_value("0")
            self._risk_chart.set_counts(0, 0, 0)
            self._comp_table.set_rows(())
            return

        ent_ids = [e.id for e in ents]
        try:
            latest_map = self._services.risk.get_latest_batch(self._actor, ent_ids)
        except AuthorizationError as exc:
            self._portfolio_restricted = True
            self._portfolio_rows = []
            self._portfolio_counts = (0, 0, 0, 0)
            self._portfolio_banner.set_tone("danger", f"Risk read access restricted: {exc}")
            self._portfolio_banner.show()
            self._assess_btn.setEnabled(False)
            self._comp_table.set_rows(())
            self._risk_chart.set_counts(0, 0, 0)
            return

        self._portfolio_restricted = False
        self._assess_btn.setEnabled(not self._is_running)

        fin_restricted = False
        summary_map = {}
        try:
            summary_map = self._services.financials.get_summaries_batch(self._actor, ent_ids)
        except AuthorizationError:
            fin_restricted = True

        counts = {RiskLevel.LOW: 0, RiskLevel.MEDIUM: 0, RiskLevel.HIGH: 0}
        rows: list[_PortfolioRow] = []
        for ent in ents:
            latest = latest_map.get(ent.id)
            if latest is None:
                continue
            counts[latest.level] += 1
            summ = summary_map.get(ent.id)
            rows.append(
                _PortfolioRow(
                    enterprise_id=ent.id,
                    enterprise_name=ent.name,
                    score=latest.score,
                    level=latest.level.value,
                    net_cash_flow_minor=summ.net_cash_flow_minor if summ is not None else None,
                    outstanding_loan_minor=summ.outstanding_loan_minor if summ is not None else None,
                    currency=summ.currency if summ is not None else "INR",
                    financials_restricted=fin_restricted,
                )
            )

        rows.sort(key=lambda r: r.score, reverse=True)
        self._portfolio_rows = rows
        self._portfolio_counts = (
            len(ents),
            counts[RiskLevel.LOW],
            counts[RiskLevel.MEDIUM],
            counts[RiskLevel.HIGH],
        )
        total_assessed = sum(counts.values())
        self._kpi_cards["assessed"].set_value(f"{total_assessed} / {len(ents)}")
        self._kpi_cards["low"].set_value(str(counts[RiskLevel.LOW]))
        self._kpi_cards["medium"].set_value(str(counts[RiskLevel.MEDIUM]))
        self._kpi_cards["high"].set_value(str(counts[RiskLevel.HIGH]))
        self._risk_chart.set_counts(
            low=counts[RiskLevel.LOW],
            medium=counts[RiskLevel.MEDIUM],
            high=counts[RiskLevel.HIGH],
        )
        self._portfolio_banner.hide()
        self._apply_band_filter()

    def _apply_band_filter(self) -> None:
        """Filter cached portfolio rows in memory (zero SQL queries)."""
        band_filter = str(self._band_filter.currentData() or "")
        if not band_filter:
            filtered = self._portfolio_rows
        else:
            filtered = [r for r in self._portfolio_rows if r.level == band_filter]
        self._comp_table.set_rows(filtered)

    def _on_comp_row_selected(self, row: object) -> None:
        """Synchronize enterprise selector & inspector when user clicks or arrows in table."""
        if self._syncing_selection or not isinstance(row, _PortfolioRow):
            return
        self._syncing_selection = True
        try:
            for idx in range(self._enterprise_combo.count()):
                if self._enterprise_combo.itemData(idx) == row.enterprise_id:
                    if self._enterprise_combo.currentIndex() != idx:
                        self._enterprise_combo.setCurrentIndex(idx)
                    break
        finally:
            self._syncing_selection = False

    def _on_combo_changed(self) -> None:
        self._load_enterprise_risk()

    def _load_enterprise_risk(self) -> None:
        if self._services is None or self._actor is None:
            self._assessments = []
            self._badge.set_level("unassessed")
            self._gauge.set_unavailable("unassessed")
            self._detail_wrap.hide()
            self._empty.show()
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            self._assessments = []
            self._badge.set_level("unassessed")
            self._gauge.set_unavailable("unassessed")
            self._detail_wrap.hide()
            self._empty.show()
            return

        try:
            self._assessments = self._services.risk.list_assessments(self._actor, ent_id, limit=20)
        except AuthorizationError as exc:
            self._assessments = []
            self._badge.set_level("unavailable")
            self._gauge.set_unavailable("unavailable")
            if not self._portfolio_restricted:
                self._show_status("danger", f"Risk inspection restricted: {exc}")
            self._empty.set_content(
                "Risk access restricted",
                "Your role does not include permission to inspect risk assessments.",
                show_action=False,
            )
            self._detail_wrap.hide()
            self._empty.show()
            return
        except Exception as exc:
            self._assessments = []
            self._badge.set_level("unavailable")
            self._gauge.set_unavailable("unavailable")
            self._show_status("danger", f"Database error loading risk history: {exc}")
            self._empty.set_content(
                "Unable to load risk assessment",
                "A database error occurred while loading risk history. Try refreshing.",
                show_action=False,
            )
            self._detail_wrap.hide()
            self._empty.show()
            return

        self._empty.set_content(
            "No risk assessment for this enterprise",
            (
                "Run a deterministic risk assessment to inspect rule factors, "
                "observed financial evidence, and advisory recommendations."
            ),
            show_action=True,
        )
        if not self._assessments:
            self._badge.set_level("unassessed")
            self._gauge.set_unavailable("unassessed")
            self._detail_wrap.hide()
            self._empty.show()
            return

        self._empty.hide()
        self._detail_wrap.show()
        self._history_list.blockSignals(True)
        self._history_list.clear()
        for a in self._assessments:
            self._history_list.addItem(
                QListWidgetItem(
                    f"{_band_label(a.level.value)} ({a.score}/100) · "
                    f"{format_datetime_human(a.created_at, include_time=False)}"
                )
            )
        self._history_list.setCurrentRow(0)
        self._history_list.blockSignals(False)
        self._display_assessment(self._assessments[0])

    def _on_history_selected(self, row: int) -> None:
        if 0 <= row < len(self._assessments):
            self._display_assessment(self._assessments[row])

    def _display_assessment(self, item: RiskAssessment) -> None:
        self._badge.set_level(item.level, score=item.score, show_suffix=True)
        self._gauge.set_score(item.score, item.level.value)
        self._engine_meta.setText(
            f"Engine: {item.engine_name} v{item.engine_version} · "
            f"Assessed: {format_datetime_human(item.created_at)} · "
            f"{len(item.factors)} rule(s) triggered"
        )
        self._factors_table.set_rows(item.factors)

        if item.recommendations:
            rec_lines = [
                f"• {r.reason}\n  Evidence: {format_evidence_text(r.evidence)} | "
                f"Confidence: {r.confidence} | Review Window: {r.time_window}\n  {r.disclaimer}"
                for r in item.recommendations
            ]
            self._recs_label.setText("\n\n".join(rec_lines))
        else:
            self._recs_label.setText(
                "No elevated risk flags were triggered on the analyzed dataset. "
                "Continue routine ledger updates and periodic human review."
            )

    def _run_assessment(self) -> None:
        if self._services is None or self._actor is None or self._is_running:
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            self._show_status("warning", "Select an enterprise before running a risk assessment.")
            return
        services = self._services
        actor = self._actor
        ent_label = self._enterprise_names.get(ent_id, ent_id)

        if self._db_executor is None or self._task_runner is None:
            try:
                services.risk.require_assess_permission(actor)
                inputs = services.pipeline.load_feature_inputs(
                    enterprise_id=ent_id,
                    location_key="default",
                    commodity="general",
                    start_date="2020-01-01",
                    end_date=date.today().isoformat(),
                )
                summary = services.financials.get_summary(actor, ent_id)
                dataset = services.pipeline.compute_feature_dataset(inputs)
                assessment = services.risk.compute_risk_assessment(
                    actor,
                    enterprise_id=ent_id,
                    dataset=dataset,
                    outstanding_loan_minor=summary.outstanding_loan_minor,
                )
                services.pipeline.save_feature_dataset(dataset)
                saved = services.risk.save_risk_assessment(actor, assessment)
                self._on_assessment_completed(ent_id, ent_label, saved)
            except (ValueError, AuthorizationError) as exc:
                self._show_status("danger", f"Risk assessment error: {exc}")
            except Exception as exc:
                self._show_status("danger", f"Unexpected risk assessment failure: {exc}")
            return

        # Strict 3-lane execution:
        #   Stage 1 [DbExecutor] : permission check + SQLite reads -> immutable DTOs
        #   Stage 2 [TaskRunner] : pure CPU dataset build + rule/classifier scoring (DbExecutor FREE)
        #   Stage 3 [DbExecutor] : persist dataset + assessment + audit record
        db_executor = self._db_executor
        task_runner = self._task_runner
        self._run_generation += 1
        gen = self._run_generation
        cancel_event = threading.Event()
        self._active_cancel_event = cancel_event
        page_ref = weakref.ref(self)
        self._set_running_state(
            True,
            f"Loading risk inputs for {ent_label}...",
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
            pg._show_status("danger", f"Risk assessment failed: {exc}")

        def _stage1_load() -> tuple[FeatureDatasetInputs, int]:
            if cancel_event.is_set():
                raise DbTaskCancelledError("Cancelled before loading risk inputs")
            services.risk.require_assess_permission(actor)
            inputs = services.pipeline.load_feature_inputs(
                enterprise_id=ent_id,
                location_key="default",
                commodity="general",
                start_date="2020-01-01",
                end_date=date.today().isoformat(),
            )
            if cancel_event.is_set():
                raise DbTaskCancelledError("Cancelled before financial summary read")
            summary = services.financials.get_summary(actor, ent_id)
            return (inputs, summary.outstanding_loan_minor)

        def _on_stage3_success(saved_assessment: RiskAssessment) -> None:
            pg = page_ref()
            if pg is None or gen != pg._run_generation or cancel_event.is_set():
                return
            pg._clear_active_handles()
            pg._set_running_state(False)
            pg._on_assessment_completed(ent_id, ent_label, saved_assessment)

        def _on_stage2_success(computed: tuple[FeatureDataset, RiskAssessment]) -> None:
            if _is_stale():
                return
            pg = page_ref()
            if pg is None:
                return
            pg._active_task_handle = None
            dataset, assessment = computed
            pg._set_running_state(True, f"Saving risk assessment for {ent_label}...")

            def _stage3_persist() -> RiskAssessment:
                if cancel_event.is_set():
                    raise DbTaskCancelledError("Cancelled before risk assessment persistence")
                services.pipeline.save_feature_dataset(dataset)
                return services.risk.save_risk_assessment(actor, assessment)

            persist_handle = db_executor.submit(
                "risk_persist",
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

        def _on_stage1_success(payload: tuple[FeatureDatasetInputs, int]) -> None:
            if _is_stale():
                return
            pg = page_ref()
            if pg is None:
                return
            pg._active_db_handle = None
            inputs, outstanding_loan_minor = payload
            pg._set_running_state(
                True, f"Evaluating risk rules for {ent_label}..."
            )

            def _stage2_compute(
                task_cancel: threading.Event,
                report_progress: object,
            ) -> tuple[FeatureDataset, RiskAssessment]:
                del report_progress
                if cancel_event.is_set() or task_cancel.is_set():
                    raise TaskCancelledError("Cancelled before feature computation")
                dataset = services.pipeline.compute_feature_dataset(inputs)
                if cancel_event.is_set() or task_cancel.is_set():
                    raise TaskCancelledError("Cancelled before risk scoring")
                assessment = services.risk.compute_risk_assessment(
                    actor,
                    enterprise_id=ent_id,
                    dataset=dataset,
                    outstanding_loan_minor=outstanding_loan_minor,
                )
                return (dataset, assessment)

            task_handle = task_runner.submit(
                "risk_compute",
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
            "risk_load",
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

    def _on_assessment_completed(
        self,
        ent_id: str,
        ent_label: str,
        assessment: RiskAssessment,
    ) -> None:
        if self._event_bus is not None:
            self._event_bus.publish(
                RiskAssessmentCompleted(enterprise_id=ent_id, assessment_id=assessment.id)
            )
        self._populate_portfolio_overview()
        if self._enterprise_combo.currentData() == ent_id:
            self._load_enterprise_risk()
            self._show_status(
                "success",
                f"Risk assessment saved for {ent_label}: "
                f"{_band_label(assessment.level.value)} ({assessment.score}/100).",
            )
        else:
            self._show_status(
                "success",
                f"Risk assessment saved for {ent_label}: "
                f"{_band_label(assessment.level.value)} ({assessment.score}/100) (background enterprise).",
            )
