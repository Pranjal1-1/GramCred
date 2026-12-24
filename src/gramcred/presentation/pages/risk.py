"""Risk Management page — Calm Precision Fintech explainable risk intelligence.

Clearly distinguishes actual financial facts, calculated deterministic risk
indicators, and advisory assessments (human review required). Never fabricates
risk scores or recommendations.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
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

from gramcred.domain.entities.identity import AuthorizationError
from gramcred.domain.entities.risk import RiskAssessment, RiskLevel
from gramcred.presentation.design_system.charts import RiskDonutChart
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    KpiCard,
    RiskGaugeBar,
    SectionCard,
    StatusBadge,
)
from gramcred.presentation.design_system.formatters import (
    format_currency,
    format_datetime_human,
    format_evidence_text,
)
from gramcred.presentation.design_system.icons import svg_icon
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class RiskPage(QWidget):
    """Explainable deterministic risk scoring & portfolio risk workspace."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._assessments: list[RiskAssessment] = []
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
        self._notice_banner.apply_theme(palette)
        for card in self._kpi_cards.values():
            card.apply_theme(palette)
        self._risk_chart.apply_theme(palette)
        self._gauge.apply_theme(palette)
        if self._services is not None and self._actor is not None:
            self._populate_portfolio_overview()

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
            title="Risk Management",
            subtitle="Deterministic rule-based risk factors, underlying financial facts, and advisory guidance",
        )
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setIconSize(QSize(15, 15))
        self._refresh_btn.clicked.connect(self.refresh)
        header.add_action(self._refresh_btn)

        self._assess_btn = QPushButton("Run Risk Assessment")
        self._assess_btn.setObjectName("PrimaryButton")
        self._assess_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._assess_btn.clicked.connect(self._run_assessment)
        header.add_action(self._assess_btn)
        layout.addWidget(header)

        # Portfolio Risk KPIs
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._kpi_cards: dict[str, KpiCard] = {
            "assessed": KpiCard("Assessed", "0", icon_name="enterprises", accent_tone="primary"),
            "low": KpiCard("Low Risk", "0", icon_name="check", accent_tone="success"),
            "medium": KpiCard("Medium Risk", "0", icon_name="alert", accent_tone="warning"),
            "high": KpiCard("High Risk", "0", icon_name="risk", accent_tone="danger"),
        }
        for card in self._kpi_cards.values():
            kpi_row.addWidget(card)
        layout.addLayout(kpi_row)

        self._notice_banner = Banner(
            "Advisory decision support only: observed financial facts feed deterministic "
            "rules to produce risk indicators. Risk classifications are never automated lending "
            "decisions and always require qualified human review.",
            tone="warning",
        )
        layout.addWidget(self._notice_banner)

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
            "Latest assessed score vs. actual ledger facts",
        )
        self._band_filter = QComboBox()
        self._band_filter.addItem("All Risk Bands", "")
        self._band_filter.addItem("High Risk", RiskLevel.HIGH.value)
        self._band_filter.addItem("Medium Risk", RiskLevel.MEDIUM.value)
        self._band_filter.addItem("Low Risk", RiskLevel.LOW.value)
        self._band_filter.currentIndexChanged.connect(self._populate_portfolio_overview)
        comp_card.add_header_widget(self._band_filter)

        self._comp_table = QTableWidget(0, 5)
        self._comp_table.setHorizontalHeaderLabels(
            ["Enterprise", "Score", "Band", "Net Cash Flow", "Outstanding Loan"]
        )
        self._comp_table.verticalHeader().setVisible(False)
        self._comp_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._comp_table.setAlternatingRowColors(True)
        self._comp_table.setMinimumHeight(200)
        ch = self._comp_table.horizontalHeader()
        ch.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3, 4):
            ch.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        comp_card.body_layout.addWidget(self._comp_table)
        overview_row.addWidget(comp_card, 2)
        layout.addLayout(overview_row)

        # Enterprise Deep-Dive Selector Bar
        filter_card = QFrame()
        filter_card.setObjectName("SectionCard")
        filter_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        filter_row = QHBoxLayout(filter_card)
        filter_row.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        filter_row.setSpacing(SPACING.sm)
        filter_row.addWidget(QLabel("Inspect Enterprise:"))
        self._enterprise_combo = QComboBox()
        self._enterprise_combo.setMinimumWidth(280)
        self._enterprise_combo.currentIndexChanged.connect(self._load_enterprise_risk)
        filter_row.addWidget(self._enterprise_combo, 1)
        self._badge = StatusBadge("Unassessed", tone="neutral")
        filter_row.addWidget(self._badge)
        layout.addWidget(filter_card)

        self._empty = EmptyState(
            icon_char="risk",
            title="No risk assessment yet",
            message=(
                "Select an enterprise and run a deterministic risk assessment to inspect "
                "rule factors, observed financial evidence, and advisory recommendations."
            ),
            action_label="Run Risk Assessment",
        )
        self._empty.action_requested.connect(self._run_assessment)
        layout.addWidget(self._empty)

        # Selected enterprise detail workspace
        self._detail_wrap = QWidget()
        dw = QVBoxLayout(self._detail_wrap)
        dw.setContentsMargins(0, 0, 0, 0)
        dw.setSpacing(SPACING.md)

        score_card = SectionCard(
            "Calculated Risk Indicators",
            "Deterministic score and triggered rule evidence",
        )
        self._gauge = RiskGaugeBar()
        score_card.body_layout.addWidget(self._gauge)
        self._engine_meta = QLabel("")
        self._engine_meta.setObjectName("MutedLabel")
        score_card.body_layout.addWidget(self._engine_meta)

        self._factors_table = QTableWidget(0, 5)
        self._factors_table.setHorizontalHeaderLabels(
            ["Rule Code", "Factor", "Points", "Source", "Observed Evidence"]
        )
        self._factors_table.verticalHeader().setVisible(False)
        self._factors_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._factors_table.setAlternatingRowColors(True)
        self._factors_table.setMinimumHeight(180)
        fh = self._factors_table.horizontalHeader()
        fh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        fh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        fh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        fh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        fh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        score_card.body_layout.addWidget(self._factors_table)
        dw.addWidget(score_card)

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
        self._history_list.currentRowChanged.connect(self._on_history_selected)
        hist_card.body_layout.addWidget(self._history_list)
        rec_row.addWidget(hist_card, 1)
        dw.addLayout(rec_row)

        self._detail_wrap.hide()
        layout.addWidget(self._detail_wrap)

        scroll.setWidget(container)
        root.addWidget(scroll)

    def refresh(self) -> None:
        current = str(self._enterprise_combo.currentData() or "")
        self._enterprise_combo.blockSignals(True)
        self._enterprise_combo.clear()
        has_ctx = self._services is not None and self._actor is not None
        self._assess_btn.setEnabled(has_ctx)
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
        self._populate_portfolio_overview()
        self._load_enterprise_risk()

    def _populate_portfolio_overview(self) -> None:
        if self._services is None or self._actor is None:
            return
        try:
            ents = self._services.enterprises.list_enterprises(self._actor, limit=500)
        except AuthorizationError:
            return

        band_filter = str(self._band_filter.currentData() or "")
        counts = {RiskLevel.LOW: 0, RiskLevel.MEDIUM: 0, RiskLevel.HIGH: 0}
        rows: list[tuple[str, int, str, int | None, int | None, str]] = []

        for ent in ents:
            try:
                risks = self._services.risk.list_assessments(self._actor, ent.id, limit=1)
            except AuthorizationError:
                continue
            if not risks:
                continue
            latest = risks[0]
            counts[latest.level] += 1
            if band_filter and latest.level.value != band_filter:
                continue

            net_minor: int | None = None
            loan_minor: int | None = None
            curr = "INR"
            try:
                summ = self._services.financials.get_summary(self._actor, ent.id)
                net_minor = summ.net_cash_flow_minor
                loan_minor = summ.outstanding_loan_minor
                curr = summ.currency
            except AuthorizationError:
                pass
            rows.append((ent.name, latest.score, latest.level.value, net_minor, loan_minor, curr))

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

        rows.sort(key=lambda r: r[1], reverse=True)
        self._comp_table.setRowCount(len(rows))
        p = self._palette
        for idx, (name, score, lvl, net, loan, curr) in enumerate(rows):
            self._comp_table.setItem(idx, 0, QTableWidgetItem(name))
            sc_item = QTableWidgetItem(f"{score}/100")
            sc_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._comp_table.setItem(idx, 1, sc_item)

            band_item = QTableWidgetItem(lvl.upper())
            b_color = {
                "high": p.risk_high.hex(),
                "medium": p.risk_medium.hex(),
            }.get(lvl, p.risk_low.hex())
            band_item.setForeground(QColor(b_color))
            self._comp_table.setItem(idx, 2, band_item)

            net_item = QTableWidgetItem(format_currency(net, curr) if net is not None else "-")
            net_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._comp_table.setItem(idx, 3, net_item)

            loan_item = QTableWidgetItem(format_currency(loan, curr) if loan is not None else "-")
            loan_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._comp_table.setItem(idx, 4, loan_item)

    def _load_enterprise_risk(self) -> None:
        if self._services is None or self._actor is None:
            self._assessments = []
            self._detail_wrap.hide()
            self._empty.show()
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            self._assessments = []
            self._badge.set_tone("neutral", "No Enterprise")
            self._detail_wrap.hide()
            self._empty.show()
            return

        try:
            self._assessments = self._services.risk.list_assessments(self._actor, ent_id, limit=20)
        except AuthorizationError as exc:
            self._assessments = []
            self._badge.set_tone("danger", "Restricted")
            self._recs_label.setText(str(exc))
            self._detail_wrap.hide()
            self._empty.show()
            return

        if not self._assessments:
            self._badge.set_tone("neutral", "Unassessed")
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
                    f"{a.level.value.upper()} ({a.score}/100) · "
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
        tone = {
            RiskLevel.LOW: "success",
            RiskLevel.MEDIUM: "warning",
            RiskLevel.HIGH: "danger",
        }[item.level]
        self._badge.set_tone(tone, f"{item.level.value.upper()} RISK ({item.score}/100)")
        self._gauge.set_score(item.score, item.level.value)
        self._engine_meta.setText(
            f"Engine: {item.engine_name} v{item.engine_version} · "
            f"Assessed: {format_datetime_human(item.created_at)} · "
            f"{len(item.factors)} rule(s) triggered"
        )

        self._factors_table.setRowCount(len(item.factors))
        for idx, fac in enumerate(item.factors):
            self._factors_table.setItem(idx, 0, QTableWidgetItem(fac.code))
            self._factors_table.setItem(idx, 1, QTableWidgetItem(fac.label))
            pts = QTableWidgetItem(f"+{fac.points}")
            pts.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._factors_table.setItem(idx, 2, pts)
            self._factors_table.setItem(idx, 3, QTableWidgetItem(fac.source.title()))
            self._factors_table.setItem(
                idx, 4, QTableWidgetItem(format_evidence_text(fac.evidence))
            )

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
        if self._services is None or self._actor is None:
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            return
        try:
            dataset = self._services.pipeline.build_feature_dataset(
                enterprise_id=ent_id,
                location_key="default",
                commodity="general",
                start_date="2020-01-01",
                end_date=date.today().isoformat(),
            )
            summary = self._services.financials.get_summary(self._actor, ent_id)
            self._services.risk.assess_risk(
                self._actor,
                enterprise_id=ent_id,
                dataset_id=dataset.id,
                outstanding_loan_minor=summary.outstanding_loan_minor,
            )
            self._populate_portfolio_overview()
            self._load_enterprise_risk()
        except (ValueError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Risk Assessment Error", str(exc))
