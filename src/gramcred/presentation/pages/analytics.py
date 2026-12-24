"""Analytics workspace — replaces PlaceholderPage with live service-backed analysis.

Every metric is derived exclusively from existing RBAC-gated services
(FinancialService, EnterpriseService, RiskService). Unsupported metrics are
clearly omitted rather than fabricated.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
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

from gramcred.domain.entities.financial import TransactionType
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.charts import (
    CashFlowLineChart,
    IncomeExpenseBarChart,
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
    humanize_label,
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


_RANGE_OPTIONS: tuple[tuple[str, str], ...] = (
    ("All Time", "all"),
    ("Last 30 Days", "30"),
    ("Last 90 Days", "90"),
    ("Last 6 Months", "180"),
    ("This Year", "ytd"),
)


def _cutoff(range_key: str) -> str | None:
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


def _month_short(ym: str) -> str:
    try:
        return date.fromisoformat(f"{ym}-01").strftime("%b %y")
    except ValueError:
        return ym


class AnalyticsPage(QWidget):
    """Live financial & data-coverage analytics workspace."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._palette: ColorPalette = LIGHT_PALETTE
        self._setup_ui()
        self.apply_theme(self._palette)

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        self._services = services
        self._actor = actor
        self._populate_enterprises()
        self.refresh()

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._refresh_btn.setIcon(svg_icon("refresh", palette.text_primary.hex(), size=15))
        self._empty.apply_theme(palette)
        self._coverage_banner.apply_theme(palette)
        for card in self._kpi_cards.values():
            card.apply_theme(palette)
        self._bar_chart.apply_theme(palette)
        self._line_chart.apply_theme(palette)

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
            title="Analytics",
            subtitle="Category breakdown, loan balances, monthly comparisons, and ledger data coverage",
        )
        self._date_combo = QComboBox()
        self._date_combo.setMinimumWidth(140)
        for label, key in _RANGE_OPTIONS:
            self._date_combo.addItem(label, key)
        self._date_combo.currentIndexChanged.connect(self.refresh)
        header.add_action(self._date_combo)

        self._ent_combo = QComboBox()
        self._ent_combo.setMinimumWidth(220)
        self._ent_combo.addItem("All Enterprises", "")
        self._ent_combo.currentIndexChanged.connect(self.refresh)
        header.add_action(self._ent_combo)

        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setIconSize(QSize(15, 15))
        self._refresh_btn.clicked.connect(self._on_refresh)
        header.add_action(self._refresh_btn)
        layout.addWidget(header)

        self._empty = EmptyState(
            icon_char="analytics",
            title="No analytics data yet",
            message="Record financial transactions across your enterprises to unlock category, loan, and trend analytics.",
        )
        layout.addWidget(self._empty, 1)

        self._workspace = QWidget()
        ws = QVBoxLayout(self._workspace)
        ws.setContentsMargins(0, 0, 0, 0)
        ws.setSpacing(SPACING.md)

        # 4 KPI Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._kpi_cards: dict[str, KpiCard] = {
            "income": KpiCard("Income", "-", icon_name="trending_up", accent_tone="success"),
            "expense": KpiCard("Expenses", "-", icon_name="trending_down", accent_tone="danger"),
            "mom": KpiCard("Latest MoM Net", "-", icon_name="analytics", accent_tone="info"),
            "quality": KpiCard("Data Warnings", "-", icon_name="alert", accent_tone="warning"),
        }
        for card in self._kpi_cards.values():
            kpi_row.addWidget(card)
        ws.addLayout(kpi_row)

        self._coverage_banner = Banner("", tone="info")
        ws.addWidget(self._coverage_banner)

        # Charts Row
        charts_row = QHBoxLayout()
        charts_row.setSpacing(SPACING.md)
        bar_card = SectionCard("Income vs. Expenses", "Monthly effective ledger totals")
        self._bar_chart = IncomeExpenseBarChart()
        self._bar_chart.setMinimumHeight(240)
        bar_card.body_layout.addWidget(self._bar_chart)
        charts_row.addWidget(bar_card, 1)

        line_card = SectionCard("Net Cash-Flow Trend", "Period-over-period surplus or deficit")
        self._line_chart = CashFlowLineChart()
        self._line_chart.setMinimumHeight(240)
        line_card.body_layout.addWidget(self._line_chart)
        charts_row.addWidget(line_card, 1)
        ws.addLayout(charts_row)

        # Category & Loan Breakdown Row
        detail_row = QHBoxLayout()
        detail_row.setSpacing(SPACING.md)

        cat_card = SectionCard("Category Breakdown", "Income & expense totals grouped by category")
        self._cat_table = QTableWidget(0, 5)
        self._cat_table.setHorizontalHeaderLabels(
            ["Category", "Type", "Entries", "Total", "Share"]
        )
        self._cat_table.verticalHeader().setVisible(False)
        self._cat_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._cat_table.setAlternatingRowColors(True)
        self._cat_table.setMinimumHeight(220)
        ch = self._cat_table.horizontalHeader()
        ch.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3, 4):
            ch.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        cat_card.body_layout.addWidget(self._cat_table)
        detail_row.addWidget(cat_card, 1)

        loan_card = SectionCard("Loan & Balance Analysis", "Disbursed, repaid, and outstanding principal")
        self._loan_table = QTableWidget(0, 4)
        self._loan_table.setHorizontalHeaderLabels(
            ["Enterprise", "Disbursed", "Repaid", "Outstanding"]
        )
        self._loan_table.verticalHeader().setVisible(False)
        self._loan_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._loan_table.setAlternatingRowColors(True)
        self._loan_table.setMinimumHeight(220)
        lh = self._loan_table.horizontalHeader()
        lh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            lh.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        loan_card.body_layout.addWidget(self._loan_table)
        detail_row.addWidget(loan_card, 1)
        ws.addLayout(detail_row)

        # Data Quality Summary Note
        dq_card = SectionCard(
            "Data Quality & Coverage Notes",
            "Computed live via FinancialService.run_data_quality_checks",
        )
        self._dq_label = QLabel("")
        self._dq_label.setObjectName("SecondaryLabel")
        self._dq_label.setWordWrap(True)
        dq_card.body_layout.addWidget(self._dq_label)
        ws.addWidget(dq_card)

        self._workspace.hide()
        layout.addWidget(self._workspace)

        scroll.setWidget(container)
        root.addWidget(scroll)

    def _on_refresh(self) -> None:
        self._populate_enterprises()
        self.refresh()

    def _populate_enterprises(self) -> None:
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
        sel = 0
        for idx, ent in enumerate(ents, start=1):
            self._ent_combo.addItem(f"{ent.code} — {ent.name}", ent.id)
            if ent.id == current:
                sel = idx
        self._ent_combo.setCurrentIndex(sel)
        self._ent_combo.blockSignals(False)

    def refresh(self) -> None:
        if self._services is None or self._actor is None:
            self._workspace.hide()
            self._empty.show()
            return
        try:
            all_ents = self._services.enterprises.list_enterprises(self._actor, limit=500)
        except AuthorizationError:
            self._workspace.hide()
            self._empty.show()
            return
        if not all_ents:
            self._workspace.hide()
            self._empty.show()
            return

        selected_ent = str(self._ent_combo.currentData() or "")
        cutoff = _cutoff(str(self._date_combo.currentData() or "all"))
        ents = [e for e in all_ents if e.id == selected_ent] if selected_ent else all_ents

        monthly_inc: dict[str, int] = defaultdict(int)
        monthly_exp: dict[str, int] = defaultdict(int)
        cat_totals: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])  # [count, minor]
        loan_rows: list[tuple[str, int, int, int]] = []
        issue_counts: dict[str, int] = defaultdict(int)
        total_inc = 0
        total_exp = 0
        tx_count = 0
        currency = "INR"

        for ent in ents:
            disb = 0
            repaid = 0
            try:
                txs = self._services.financials.list_transactions(self._actor, ent.id, limit=5000)
            except AuthorizationError:
                txs = []

            reversed_ids = {t.reversal_of_id for t in txs if t.reversal_of_id is not None}
            for tx in txs:
                if tx.tx_type == TransactionType.REVERSAL or tx.id in reversed_ids:
                    continue
                if cutoff is not None and tx.occurred_on < cutoff:
                    continue
                currency = tx.currency
                tx_count += 1
                ym = tx.occurred_on[:7]
                cat = tx.category.strip() or "Uncategorized"
                if tx.tx_type == TransactionType.INCOME:
                    total_inc += tx.amount_minor
                    monthly_inc[ym] += tx.amount_minor
                    cat_totals[(cat, "income")][0] += 1
                    cat_totals[(cat, "income")][1] += tx.amount_minor
                elif tx.tx_type == TransactionType.EXPENSE:
                    total_exp += tx.amount_minor
                    monthly_exp[ym] += tx.amount_minor
                    cat_totals[(cat, "expense")][0] += 1
                    cat_totals[(cat, "expense")][1] += tx.amount_minor
                elif tx.tx_type == TransactionType.LOAN_DISBURSEMENT:
                    disb += tx.amount_minor
                elif tx.tx_type == TransactionType.REPAYMENT:
                    repaid += tx.amount_minor

            if disb > 0 or repaid > 0:
                loan_rows.append((ent.name, disb, repaid, max(0, disb - repaid)))

            try:
                for issue in self._services.financials.run_data_quality_checks(self._actor, ent.id):
                    issue_counts[issue.code] += 1
            except AuthorizationError:
                pass

        if tx_count == 0:
            self._workspace.hide()
            self._empty.show()
            return

        self._empty.hide()
        self._workspace.show()

        months = sorted(set(monthly_inc.keys()) | set(monthly_exp.keys()))
        self._kpi_cards["income"].set_value(
            format_currency(total_inc, currency),
            hint=f"{len(months)} active month(s)",
        )
        self._kpi_cards["expense"].set_value(
            format_currency(total_exp, currency),
            hint=f"{tx_count} effective entries",
        )
        if len(months) >= 2:
            prev_m, curr_m = months[-2], months[-1]
            prev_net = monthly_inc[prev_m] - monthly_exp[prev_m]
            curr_net = monthly_inc[curr_m] - monthly_exp[curr_m]
            delta = curr_net - prev_net
            self._kpi_cards["mom"].set_tone("success" if delta >= 0 else "danger")
            self._kpi_cards["mom"].set_value(
                format_currency(delta, currency, signed=True),
                hint=f"{_month_short(curr_m)} vs. {_month_short(prev_m)}",
            )
        else:
            self._kpi_cards["mom"].set_tone("info")
            self._kpi_cards["mom"].set_value(
                "N/A",
                hint="Need ≥ 2 months for comparison",
            )

        total_issues = sum(issue_counts.values())
        self._kpi_cards["quality"].set_tone("warning" if total_issues > 0 else "success")
        self._kpi_cards["quality"].set_value(
            str(total_issues),
            hint="Zero warnings" if total_issues == 0 else "See coverage notes",
        )

        self._coverage_banner.set_tone(
            "info",
            f"Source: {tx_count} effective ledger entry(s) across {len(ents)} enterprise(s) and "
            f"{len(months)} month(s). Multi-year YoY metrics are omitted until ≥ 24 months exist.",
        )

        labels = [_month_short(m) for m in months]
        inc_vals = [monthly_inc[m] for m in months]
        exp_vals = [monthly_exp[m] for m in months]
        net_vals = [monthly_inc[m] - monthly_exp[m] for m in months]
        self._bar_chart.set_data(labels, inc_vals, exp_vals, currency=currency)
        self._line_chart.set_data(labels, net_vals, currency=currency)

        # Category Breakdown Table
        sorted_cats = sorted(cat_totals.items(), key=lambda kv: kv[1][1], reverse=True)
        self._cat_table.setRowCount(len(sorted_cats))
        p = self._palette
        for idx, ((cat_name, t_kind), (cnt, minor)) in enumerate(sorted_cats):
            denom = total_inc if t_kind == "income" else total_exp
            share = f"{(minor / denom) * 100:.1f}%" if denom > 0 else "-"
            self._cat_table.setItem(idx, 0, QTableWidgetItem(cat_name))
            t_item = QTableWidgetItem(humanize_label(t_kind))
            t_item.setForeground(QColor(p.success.hex() if t_kind == "income" else p.danger.hex()))
            self._cat_table.setItem(idx, 1, t_item)
            c_item = QTableWidgetItem(str(cnt))
            c_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._cat_table.setItem(idx, 2, c_item)
            a_item = QTableWidgetItem(format_currency(minor, currency))
            a_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._cat_table.setItem(idx, 3, a_item)
            s_item = QTableWidgetItem(share)
            s_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._cat_table.setItem(idx, 4, s_item)

        # Loan Breakdown Table
        self._loan_table.setRowCount(len(loan_rows))
        for idx, (name, disb, rep, out) in enumerate(loan_rows):
            self._loan_table.setItem(idx, 0, QTableWidgetItem(name))
            for col_idx, val in enumerate((disb, rep, out), start=1):
                item = QTableWidgetItem(format_currency(val, currency))
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._loan_table.setItem(idx, col_idx, item)

        if issue_counts:
            parts = [f"{humanize_label(code)}: {cnt}" for code, cnt in sorted(issue_counts.items())]
            self._dq_label.setText(
                "Detected quality checks — " + " · ".join(parts) + ". "
                "Resolve missing categories or potential duplicates in Financials."
            )
        else:
            self._dq_label.setText(
                "All checked transactions passed category, date, and duplicate quality checks."
            )
