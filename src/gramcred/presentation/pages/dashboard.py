"""GramCred Dashboard — financial intelligence workspace powered by live data.

Uses Stage B Calm Precision Fintech design tokens, KpiCard, SectionCard,
Banner, and PySide6.QtCharts visualizations. Zero hardcoded figures or
fabricated historical trends.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gramcred.domain.entities.enterprise import EnterpriseStatus
from gramcred.domain.entities.financial import TransactionType
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.domain.entities.risk import RiskLevel
from gramcred.presentation.design_system.charts import (
    CashFlowLineChart,
    IncomeExpenseBarChart,
    RiskDonutChart,
)
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    KpiCard,
    SectionCard,
)
from gramcred.presentation.design_system.formatters import (
    format_currency,
    format_date_human,
    humanize_label,
)
from gramcred.presentation.design_system.icons import svg_icon
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)

if TYPE_CHECKING:
    from gramcred.domain.entities.financial import Transaction
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


_DATE_RANGES: tuple[tuple[str, str], ...] = (
    ("All Time", "all"),
    ("Last 30 Days", "30"),
    ("Last 90 Days", "90"),
    ("Last 6 Months", "180"),
    ("This Year", "ytd"),
)


def _cutoff_date(range_key: str) -> str | None:
    today = date.today()
    if range_key == "30":
        return (today - timedelta(days=30)).isoformat()
    if range_key == "90":
        return (today - timedelta(days=90)).isoformat()
    if range_key == "180":
        return (today - timedelta(days=180)).isoformat()
    if range_key == "ytd":
        return date(today.year, 1, 1).isoformat()
    return None


def _month_label(ym: str) -> str:
    """Turn ``2026-11`` into ``Nov 26`` for clean chart axis labels."""
    try:
        dt = date.fromisoformat(f"{ym}-01")
        return dt.strftime("%b %y")
    except ValueError:
        return ym


class DashboardPage(QWidget):
    """Portfolio financial intelligence dashboard backed by real GramCred records."""

    add_enterprise_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._palette: ColorPalette = LIGHT_PALETTE
        self._cards: dict[str, KpiCard] = {}
        self._setup_ui()
        self.apply_theme(self._palette)

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        self._services = services
        self._actor = actor
        self._populate_enterprise_filter()
        self.refresh()

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._refresh_btn.setIcon(svg_icon("refresh", palette.text_primary.hex(), size=15))
        self._empty.apply_theme(palette)
        self._insight_banner.apply_theme(palette)
        for card in self._cards.values():
            card.apply_theme(palette)
        self._inc_exp_chart.apply_theme(palette)
        self._trend_chart.apply_theme(palette)
        self._risk_chart.apply_theme(palette)

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.xl)
        layout.setSpacing(SPACING.md)

        # Header with filters & refresh
        header = PageHeader(
            title="Dashboard",
            subtitle="Live portfolio overview, cash-flow trends, and enterprise risk distribution",
        )
        self._date_combo = QComboBox()
        self._date_combo.setMinimumWidth(140)
        for label, key in _DATE_RANGES:
            self._date_combo.addItem(label, key)
        self._date_combo.currentIndexChanged.connect(self.refresh)
        header.add_action(self._date_combo)

        self._ent_combo = QComboBox()
        self._ent_combo.setMinimumWidth(200)
        self._ent_combo.addItem("All Enterprises", "")
        self._ent_combo.currentIndexChanged.connect(self.refresh)
        header.add_action(self._ent_combo)

        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setIconSize(QSize(15, 15))
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(self._on_refresh_clicked)
        header.add_action(self._refresh_btn)
        layout.addWidget(header)

        # Empty state when unbound or zero enterprises
        self._empty = EmptyState(
            icon_char="dashboard",
            title="Welcome to GramCred",
            message=(
                "Your live financial intelligence dashboard will populate once you "
                "add your first enterprise and record transactions."
            ),
            action_label="Add Enterprise",
        )
        self._empty.action_requested.connect(self.add_enterprise_requested.emit)
        layout.addWidget(self._empty, 1)

        # Main dashboard workspace container (kept as `_kpi_container` for test compatibility)
        self._kpi_container = QWidget()
        ws = QVBoxLayout(self._kpi_container)
        ws.setContentsMargins(0, 0, 0, 0)
        ws.setSpacing(SPACING.md)

        # 6 KPI cards (3x2 grid)
        kpi_grid = QGridLayout()
        kpi_grid.setContentsMargins(0, 0, 0, 0)
        kpi_grid.setSpacing(SPACING.md)
        card_defs = [
            ("active_enterprises", "Active Enterprises", "enterprises", "primary", 0, 0),
            ("total_income", "Total Income", "trending_up", "success", 0, 1),
            ("total_expense", "Total Expenses", "trending_down", "danger", 0, 2),
            ("net_cash_flow", "Net Cash Flow", "wallet", "primary", 1, 0),
            ("outstanding_loans", "Outstanding Loans", "financials", "warning", 1, 1),
            ("high_risk", "High-Risk Enterprises", "risk", "danger", 1, 2),
        ]
        for key, label, icon_name, tone, r, c in card_defs:
            card = KpiCard(label, "-", icon_name=icon_name, accent_tone=tone)
            self._cards[key] = card
            kpi_grid.addWidget(card, r, c)
        ws.addLayout(kpi_grid)

        # Contextual Insight Banner (derived solely from live DB data)
        self._insight_banner = Banner("", tone="info")
        ws.addWidget(self._insight_banner)

        # Charts Row 1: Income vs Expenses | Net Cash-Flow Trend
        charts_row1 = QHBoxLayout()
        charts_row1.setSpacing(SPACING.md)

        self._bar_card = SectionCard(
            "Income vs. Expenses",
            "Monthly effective ledger totals",
        )
        self._inc_exp_chart = IncomeExpenseBarChart()
        self._inc_exp_chart.setMinimumHeight(240)
        self._bar_empty_lbl = QLabel("Record dated transactions to visualize monthly comparisons.")
        self._bar_empty_lbl.setObjectName("MutedLabel")
        self._bar_empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._bar_card.body_layout.addWidget(self._inc_exp_chart)
        self._bar_card.body_layout.addWidget(self._bar_empty_lbl)
        charts_row1.addWidget(self._bar_card, 1)

        self._trend_card = SectionCard(
            "Net Cash-Flow Trend",
            "Monthly surplus or deficit across selected scope",
        )
        self._trend_chart = CashFlowLineChart()
        self._trend_chart.setMinimumHeight(240)
        self._trend_empty_lbl = QLabel("Record dated transactions to display cash-flow trends.")
        self._trend_empty_lbl.setObjectName("MutedLabel")
        self._trend_empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._trend_card.body_layout.addWidget(self._trend_chart)
        self._trend_card.body_layout.addWidget(self._trend_empty_lbl)
        charts_row1.addWidget(self._trend_card, 1)
        ws.addLayout(charts_row1)

        # Row 2: Enterprise Performance Table (2) | Risk Distribution Donut (1)
        row2 = QHBoxLayout()
        row2.setSpacing(SPACING.md)

        perf_card = SectionCard(
            "Enterprise Performance",
            "Real cash-flow and latest risk status per enterprise",
        )
        self._perf_table = QTableWidget(0, 5)
        self._perf_table.setHorizontalHeaderLabels(
            ["Enterprise", "Income", "Expenses", "Net Cash Flow", "Risk"]
        )
        self._perf_table.verticalHeader().setVisible(False)
        self._perf_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._perf_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._perf_table.setAlternatingRowColors(True)
        self._perf_table.setMinimumHeight(210)
        hdr = self._perf_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3, 4):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        perf_card.body_layout.addWidget(self._perf_table)
        row2.addWidget(perf_card, 2)

        risk_card = SectionCard(
            "Risk Distribution",
            "Latest assessed enterprise risk bands",
        )
        self._risk_chart = RiskDonutChart()
        self._risk_chart.setMinimumHeight(210)
        risk_card.body_layout.addWidget(self._risk_chart)
        row2.addWidget(risk_card, 1)
        ws.addLayout(row2)

        # Row 3: Recent Financial Activity
        recent_card = SectionCard(
            "Recent Transactions",
            "Latest effective ledger activity within selected scope",
        )
        self._recent_table = QTableWidget(0, 6)
        self._recent_table.setHorizontalHeaderLabels(
            ["Date", "Enterprise", "Type", "Category", "Description", "Amount"]
        )
        self._recent_table.verticalHeader().setVisible(False)
        self._recent_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._recent_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._recent_table.setAlternatingRowColors(True)
        self._recent_table.setMinimumHeight(220)
        rh = self._recent_table.horizontalHeader()
        rh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        rh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        rh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        rh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        rh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        rh.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        recent_card.body_layout.addWidget(self._recent_table)
        ws.addWidget(recent_card)

        self._kpi_container.hide()
        layout.addWidget(self._kpi_container)

        scroll.setWidget(container)
        root.addWidget(scroll)

    def _on_refresh_clicked(self) -> None:
        self._populate_enterprise_filter()
        self.refresh()

    def _populate_enterprise_filter(self) -> None:
        if self._services is None or self._actor is None:
            return
        current = str(self._ent_combo.currentData() or "")
        self._ent_combo.blockSignals(True)
        self._ent_combo.clear()
        self._ent_combo.addItem("All Enterprises", "")
        try:
            ents = self._services.enterprises.list_enterprises(self._actor, limit=500)
        except AuthorizationError:
            ents = []
        selected_idx = 0
        for idx, ent in enumerate(ents, start=1):
            self._ent_combo.addItem(f"{ent.code} — {ent.name}", ent.id)
            if ent.id == current:
                selected_idx = idx
        self._ent_combo.setCurrentIndex(selected_idx)
        self._ent_combo.blockSignals(False)

    def refresh(self) -> None:
        if self._services is None or self._actor is None:
            self._kpi_container.hide()
            self._empty.show()
            return

        try:
            all_ents = self._services.enterprises.list_enterprises(self._actor, limit=500)
        except AuthorizationError:
            self._kpi_container.hide()
            self._empty.show()
            return

        if not all_ents:
            self._kpi_container.hide()
            self._empty.show()
            return

        selected_ent_id = str(self._ent_combo.currentData() or "")
        range_key = str(self._date_combo.currentData() or "all")
        cutoff = _cutoff_date(range_key)

        scoped_ents = (
            [e for e in all_ents if e.id == selected_ent_id]
            if selected_ent_id
            else all_ents
        )
        ent_names = {e.id: f"{e.code} — {e.name}" for e in all_ents}

        total_income = 0
        total_expense = 0
        total_disbursed = 0
        total_repaid = 0
        income_tx_count = 0
        expense_tx_count = 0
        risk_counts = {RiskLevel.LOW: 0, RiskLevel.MEDIUM: 0, RiskLevel.HIGH: 0}
        monthly_inc: dict[str, int] = defaultdict(int)
        monthly_exp: dict[str, int] = defaultdict(int)
        perf_rows: list[tuple[str, int, int, int, str]] = []
        recent_txs: list[Transaction] = []
        currency = "INR"

        can_fin = True
        for ent in scoped_ents:
            ent_inc = 0
            ent_exp = 0
            try:
                txs = self._services.financials.list_transactions(
                    self._actor, ent.id, limit=5000
                )
            except AuthorizationError:
                can_fin = False
                txs = []

            reversed_ids = {t.reversal_of_id for t in txs if t.reversal_of_id is not None}
            effective = [
                t
                for t in txs
                if t.tx_type != TransactionType.REVERSAL
                and t.id not in reversed_ids
                and (cutoff is None or t.occurred_on >= cutoff)
            ]
            for tx in effective:
                currency = tx.currency
                ym = tx.occurred_on[:7]
                if tx.tx_type == TransactionType.INCOME:
                    ent_inc += tx.amount_minor
                    monthly_inc[ym] += tx.amount_minor
                    income_tx_count += 1
                elif tx.tx_type == TransactionType.EXPENSE:
                    ent_exp += tx.amount_minor
                    monthly_exp[ym] += tx.amount_minor
                    expense_tx_count += 1
                elif tx.tx_type == TransactionType.LOAN_DISBURSEMENT:
                    total_disbursed += tx.amount_minor
                elif tx.tx_type == TransactionType.REPAYMENT:
                    total_repaid += tx.amount_minor
                recent_txs.append(tx)

            total_income += ent_inc
            total_expense += ent_exp

            risk_label = "Unassessed"
            try:
                assessments = self._services.risk.list_assessments(self._actor, ent.id, limit=1)
                if assessments:
                    lvl = assessments[0].level
                    risk_counts[lvl] += 1
                    risk_label = f"{lvl.value.title()} ({assessments[0].score})"
            except AuthorizationError:
                risk_label = "Restricted"

            perf_rows.append((ent.name, ent_inc, ent_exp, ent_inc - ent_exp, risk_label))

        net_cash_flow = total_income - total_expense
        outstanding_loans = max(0, total_disbursed - total_repaid)
        active_count = sum(1 for e in scoped_ents if e.status == EnterpriseStatus.ACTIVE)
        archived_count = sum(1 for e in scoped_ents if e.status == EnterpriseStatus.ARCHIVED)

        self._empty.hide()
        self._kpi_container.show()

        # Populate KPI cards
        self._cards["active_enterprises"].set_value(
            f"{active_count} / {len(scoped_ents)}",
            hint=f"{archived_count} archived" if archived_count else "All active or inactive",
        )
        self._cards["total_income"].set_value(
            format_currency(total_income, currency) if can_fin else "Restricted",
            hint=f"{income_tx_count} income entries",
        )
        self._cards["total_expense"].set_value(
            format_currency(total_expense, currency) if can_fin else "Restricted",
            hint=f"{expense_tx_count} expense entries",
        )
        margin_hint = (
            f"Operating margin: {(net_cash_flow / total_income) * 100:.1f}%"
            if total_income > 0
            else "No income in selected range"
        )
        self._cards["net_cash_flow"].set_tone("success" if net_cash_flow >= 0 else "danger")
        self._cards["net_cash_flow"].set_value(
            format_currency(net_cash_flow, currency) if can_fin else "Restricted",
            hint=margin_hint,
        )
        self._cards["outstanding_loans"].set_value(
            format_currency(outstanding_loans, currency) if can_fin else "Restricted",
            hint=(
                f"Repaid: {format_currency(total_repaid, currency)}"
                if total_disbursed > 0
                else "No loan disbursements"
            ),
        )
        high_risk = risk_counts[RiskLevel.HIGH]
        self._cards["high_risk"].set_tone("danger" if high_risk > 0 else "success")
        self._cards["high_risk"].set_value(
            str(high_risk),
            hint=(
                f"Low: {risk_counts[RiskLevel.LOW]} · "
                f"Med: {risk_counts[RiskLevel.MEDIUM]} · "
                f"High: {high_risk}"
            ),
        )

        # Insights / Alert Banner (strictly factual, zero fabricated claims)
        if high_risk > 0:
            self._insight_banner.set_tone(
                "warning",
                f"Attention: {high_risk} enterprise(s) carry a High Risk rating. "
                "Open Risk Management to inspect rule evidence and advisory recommendations "
                "(human review required).",
            )
        elif net_cash_flow < 0:
            self._insight_banner.set_tone(
                "danger",
                f"Expenses exceed income by {format_currency(abs(net_cash_flow), currency)} "
                "across the selected period. Review recent expenses in Financials.",
            )
        elif total_income > 0:
            self._insight_banner.set_tone(
                "success",
                f"Portfolio cash flow is positive ({format_currency(net_cash_flow, currency)}) "
                "with zero High Risk enterprises in the selected scope.",
            )
        else:
            self._insight_banner.set_tone(
                "info",
                "Enterprises are ready. Record transactions in Financials or import a CSV "
                "to populate monthly charts and risk assessments.",
            )

        # Populate Monthly Charts
        months = sorted(set(monthly_inc.keys()) | set(monthly_exp.keys()))
        if months:
            labels = [_month_label(m) for m in months]
            inc_vals = [monthly_inc[m] for m in months]
            exp_vals = [monthly_exp[m] for m in months]
            net_vals = [monthly_inc[m] - monthly_exp[m] for m in months]
            self._inc_exp_chart.show()
            self._bar_empty_lbl.hide()
            self._inc_exp_chart.set_data(labels, inc_vals, exp_vals, currency=currency)
            self._trend_chart.show()
            self._trend_empty_lbl.hide()
            self._trend_chart.set_data(labels, net_vals, currency=currency)
        else:
            self._inc_exp_chart.hide()
            self._bar_empty_lbl.show()
            self._trend_chart.hide()
            self._trend_empty_lbl.show()

        self._risk_chart.set_counts(
            low=risk_counts[RiskLevel.LOW],
            medium=risk_counts[RiskLevel.MEDIUM],
            high=risk_counts[RiskLevel.HIGH],
        )

        # Populate Enterprise Performance Table
        perf_rows.sort(key=lambda r: r[3], reverse=True)
        self._perf_table.setRowCount(len(perf_rows))
        p = self._palette
        for idx, (name, inc, exp, net, risk_txt) in enumerate(perf_rows):
            self._perf_table.setItem(idx, 0, QTableWidgetItem(name))
            inc_item = QTableWidgetItem(format_currency(inc, currency))
            inc_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            inc_item.setForeground(QColor(p.success.hex()))
            self._perf_table.setItem(idx, 1, inc_item)

            exp_item = QTableWidgetItem(format_currency(exp, currency))
            exp_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            exp_item.setForeground(QColor(p.danger.hex()))
            self._perf_table.setItem(idx, 2, exp_item)

            net_item = QTableWidgetItem(format_currency(net, currency))
            net_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            net_item.setForeground(QColor(p.success.hex() if net >= 0 else p.danger.hex()))
            self._perf_table.setItem(idx, 3, net_item)

            r_item = QTableWidgetItem(risk_txt)
            if risk_txt.startswith("High"):
                r_item.setForeground(QColor(p.risk_high.hex()))
            elif risk_txt.startswith("Medium"):
                r_item.setForeground(QColor(p.risk_medium.hex()))
            elif risk_txt.startswith("Low"):
                r_item.setForeground(QColor(p.risk_low.hex()))
            self._perf_table.setItem(idx, 4, r_item)

        # Populate Recent Transactions (top 8 by date desc)
        recent_txs.sort(key=lambda t: (t.occurred_on, t.created_at), reverse=True)
        shown = recent_txs[:8]
        self._recent_table.setRowCount(len(shown))
        for idx, tx in enumerate(shown):
            self._recent_table.setItem(idx, 0, QTableWidgetItem(format_date_human(tx.occurred_on)))
            self._recent_table.setItem(
                idx, 1, QTableWidgetItem(ent_names.get(tx.enterprise_id, tx.enterprise_id))
            )
            self._recent_table.setItem(
                idx, 2, QTableWidgetItem(humanize_label(tx.tx_type.value))
            )
            self._recent_table.setItem(idx, 3, QTableWidgetItem(tx.category or "-"))
            self._recent_table.setItem(idx, 4, QTableWidgetItem(tx.description or "-"))
            amt_item = QTableWidgetItem(format_currency(tx.amount_minor, tx.currency))
            amt_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if tx.tx_type in {TransactionType.INCOME, TransactionType.LOAN_DISBURSEMENT}:
                amt_item.setForeground(QColor(p.success.hex()))
            elif tx.tx_type in {TransactionType.EXPENSE, TransactionType.REPAYMENT}:
                amt_item.setForeground(QColor(p.danger.hex()))
            self._recent_table.setItem(idx, 5, amt_item)
