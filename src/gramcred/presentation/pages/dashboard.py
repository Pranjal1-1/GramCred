"""GramCred Dashboard — financial intelligence workspace powered by live data.

Uses Calm Precision Fintech design tokens, PageContainer, PageHeader, KpiCard,
FinancialValue, RiskBadge, DateRangePicker, DataTable, Banner, and QtCharts.
Zero hardcoded figures, zero fabricated trends, and zero SQL in theme repaints.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gramcred.domain.entities.financial import Transaction, TransactionType
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.charts import (
    CashFlowLineChart,
    IncomeExpenseBarChart,
    RiskDonutChart,
)
from gramcred.presentation.design_system.components.data_table import ColumnDef, DataTable
from gramcred.presentation.design_system.components.date_range_picker import DateRangePicker
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_container import PageContainer
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.risk_badge import RiskBadge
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
    from PySide6.QtGui import QIcon

    from gramcred.application.analytics_service import EnterprisePerformanceRow
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


def _month_label(ym: str) -> str:
    """Turn ``2026-11`` into ``Nov 26`` for clean chart axis labels."""
    try:
        dt = date.fromisoformat(f"{ym}-01")
        return dt.strftime("%b %y")
    except ValueError:
        return ym


def _risk_icon_and_color(level_key: str | None, palette: ColorPalette) -> tuple[str, str]:
    if level_key == "high":
        return ("risk", palette.risk_high.hex())
    if level_key == "medium":
        return ("alert", palette.risk_medium.hex())
    if level_key == "low":
        return ("shield_check", palette.risk_low.hex())
    return ("info", palette.text_secondary.hex())


def _risk_table_icon(row: EnterprisePerformanceRow, palette: ColorPalette) -> QIcon:
    name, color = _risk_icon_and_color(row.risk_level, palette)
    return svg_icon(name, color, size=14)


def _risk_table_fg(row: EnterprisePerformanceRow, palette: ColorPalette) -> str | None:
    if row.risk_level == "high":
        return palette.risk_high.hex()
    if row.risk_level == "medium":
        return palette.risk_medium.hex()
    if row.risk_level == "low":
        return palette.risk_low.hex()
    return palette.text_secondary.hex()


class DashboardPage(QWidget):
    """Portfolio financial intelligence dashboard backed by real GramCred records."""

    add_enterprise_requested = Signal()
    navigate_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._palette: ColorPalette = LIGHT_PALETTE
        self._cards: dict[str, KpiCard] = {}
        self._ent_names: dict[str, str] = {}
        self._risk_counts: tuple[int, int, int] = (0, 0, 0)
        self._drill_buttons: list[QPushButton] = []
        self._setup_ui()
        self.apply_theme(self._palette)

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        self._services = services
        self._actor = actor
        self._populate_enterprise_filter()
        self.refresh()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Repaint shell widgets, charts, and DataTable cells without running SQL."""
        self._palette = palette
        self._page_container.apply_theme(palette)
        self._refresh_btn.setIcon(svg_icon("refresh", palette.text_primary.hex(), size=15))
        self._date_picker.apply_theme(palette)
        self._empty.apply_theme(palette)
        self._insight_banner.apply_theme(palette)
        self._state_banner.apply_theme(palette)
        for card in self._cards.values():
            card.apply_theme(palette)
        for badge in self._risk_summary_badges:
            badge.apply_theme(palette)
        self._sync_risk_legend_badges()
        self._inc_exp_chart.apply_theme(palette)
        self._trend_chart.apply_theme(palette)
        self._risk_chart.apply_theme(palette)
        self._perf_table.apply_theme(palette)
        self._recent_table.apply_theme(palette)
        for btn in self._drill_buttons:
            btn.setIcon(svg_icon("chevron_right", palette.primary.hex(), size=13))

    def _make_drill_button(self, label: str, target_page: str, a11y_name: str) -> QPushButton:
        btn = QPushButton(label)
        btn.setObjectName("GhostButton")
        btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        btn.setIconSize(QSize(13, 13))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setAccessibleName(a11y_name)
        btn.clicked.connect(lambda: self.navigate_requested.emit(target_page))
        self._drill_buttons.append(btn)
        return btn

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._page_container = PageContainer(scrollable=True, spacing=SPACING.md)
        root.addWidget(self._page_container, 1)

        # Standardized header with Overview eyebrow
        header = PageHeader(
            title="Dashboard",
            subtitle="Live portfolio overview, cash-flow trends, and enterprise risk distribution",
            eyebrow="Overview",
        )
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setIconSize(QSize(15, 15))
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.setAccessibleName("Refresh dashboard")
        self._refresh_btn.clicked.connect(self._on_refresh_clicked)
        header.add_action(self._refresh_btn)
        self._page_container.add_widget(header)

        # Responsive filter toolbar kept outside PageHeader so narrow windows never clip titles
        filter_bar = QFrame()
        filter_bar.setObjectName("SectionCard")
        filter_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        filter_row = QHBoxLayout(filter_bar)
        filter_row.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        filter_row.setSpacing(SPACING.sm)

        self._date_picker = DateRangePicker()
        self._date_picker.range_changed.connect(self._on_date_range_changed)
        filter_row.addWidget(self._date_picker)

        filter_row.addStretch(1)

        self._ent_combo = QComboBox()
        self._ent_combo.setMinimumWidth(190)
        self._ent_combo.setAccessibleName("Filter dashboard by enterprise")
        self._ent_combo.addItem("All Enterprises", "")
        self._ent_combo.currentIndexChanged.connect(self.refresh)
        filter_row.addWidget(self._ent_combo)
        self._page_container.add_widget(filter_bar)

        # State banner for permission restriction or load errors
        self._state_banner = Banner("", tone="warning")
        self._state_banner.hide()
        self._page_container.add_widget(self._state_banner)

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
        self._page_container.add_widget(self._empty, 1)

        # Main dashboard workspace container (kept as `_kpi_container` for test compatibility)
        self._kpi_container = QWidget()
        self._kpi_container.setObjectName("DashboardWorkspace")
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
            card = KpiCard(label, "\u2014", icon_name=icon_name, accent_tone=tone)
            self._cards[key] = card
            kpi_grid.addWidget(card, r, c)
        ws.addLayout(kpi_grid)

        # Contextual Insight Banner (derived solely from live DB data)
        self._insight_banner = Banner("", tone="info")
        ws.addWidget(self._insight_banner)

        # Charts Row 1: Income vs Expenses | Net Cash-Flow Trend (built-in D2 empty states)
        charts_row1 = QHBoxLayout()
        charts_row1.setSpacing(SPACING.md)

        self._bar_card = SectionCard(
            "Income vs. Expenses",
            "Monthly effective ledger totals",
        )
        self._inc_exp_chart = IncomeExpenseBarChart()
        self._inc_exp_chart.setMinimumHeight(240)
        self._bar_card.body_layout.addWidget(self._inc_exp_chart)
        charts_row1.addWidget(self._bar_card, 1)

        self._trend_card = SectionCard(
            "Net Cash-Flow Trend",
            "Monthly surplus or deficit across selected scope",
        )
        self._trend_chart = CashFlowLineChart()
        self._trend_chart.setMinimumHeight(240)
        self._trend_card.body_layout.addWidget(self._trend_chart)
        charts_row1.addWidget(self._trend_card, 1)
        ws.addLayout(charts_row1)

        # Row 2: Enterprise Performance Table (2) | Risk Distribution Donut (1)
        row2 = QHBoxLayout()
        row2.setSpacing(SPACING.md)

        perf_card = SectionCard(
            "Enterprise Performance",
            "Real cash-flow and latest risk status per enterprise",
        )
        perf_card.add_header_widget(
            self._make_drill_button("Enterprises", "enterprises", "Open Enterprises page")
        )
        self._perf_table: DataTable[EnterprisePerformanceRow] = DataTable(
            columns=[
                ColumnDef(
                    key="name",
                    header="Enterprise",
                    display=lambda r: r.enterprise_name,
                    tooltip=lambda r: f"{r.enterprise_code} \u2014 {r.enterprise_name}"
                    if r.enterprise_code
                    else r.enterprise_name,
                    stretch=True,
                ),
                ColumnDef(
                    key="income",
                    header="Income",
                    display=lambda r: format_currency(r.income_minor, self._currency)
                    if r.financials_available
                    else "\u2014",
                    sort_value=lambda r: r.income_minor if r.financials_available else -1,
                    alignment=Qt.AlignmentFlag.AlignRight,
                    foreground=lambda r, p: p.success.hex()
                    if r.financials_available
                    else p.text_tertiary.hex(),
                    tabular_numerals=True,
                ),
                ColumnDef(
                    key="expense",
                    header="Expenses",
                    display=lambda r: format_currency(r.expense_minor, self._currency)
                    if r.financials_available
                    else "\u2014",
                    sort_value=lambda r: r.expense_minor if r.financials_available else -1,
                    alignment=Qt.AlignmentFlag.AlignRight,
                    foreground=lambda r, p: p.danger.hex()
                    if r.financials_available
                    else p.text_tertiary.hex(),
                    tabular_numerals=True,
                ),
                ColumnDef(
                    key="net",
                    header="Net Cash Flow",
                    display=lambda r: format_currency(r.net_minor, self._currency)
                    if r.financials_available
                    else "\u2014",
                    sort_value=lambda r: r.net_minor if r.financials_available else -10**18,
                    alignment=Qt.AlignmentFlag.AlignRight,
                    foreground=lambda r, p: (
                        p.text_tertiary.hex()
                        if not r.financials_available
                        else (p.success.hex() if r.net_minor >= 0 else p.danger.hex())
                    ),
                    tabular_numerals=True,
                ),
                ColumnDef(
                    key="risk",
                    header="Risk",
                    display=lambda r: r.risk_label,
                    sort_value=lambda r: r.risk_score if r.risk_score is not None else -1,
                    foreground=_risk_table_fg,
                    icon=_risk_table_icon,
                ),
            ],
            empty_icon="enterprises",
            empty_title="No enterprise performance rows",
            empty_message="Add enterprises to view portfolio cash-flow comparisons.",
            accessible_name="Enterprise performance table",
        )
        self._perf_table.setMinimumHeight(210)
        self._perf_table.row_activated.connect(lambda _row: self.navigate_requested.emit("enterprises"))
        perf_card.body_layout.addWidget(self._perf_table)
        row2.addWidget(perf_card, 2)

        risk_card = SectionCard(
            "Risk Distribution",
            "Latest assessed enterprise risk bands",
        )
        risk_card.add_header_widget(
            self._make_drill_button("Risk", "risk", "Open Risk Management page")
        )
        self._risk_chart = RiskDonutChart()
        self._risk_chart.setMinimumHeight(185)
        risk_card.body_layout.addWidget(self._risk_chart)

        # Compact grayscale-safe RiskBadge legend summary
        badge_row = QHBoxLayout()
        badge_row.setSpacing(SPACING.xs)
        self._risk_low_badge = RiskBadge("low")
        self._risk_med_badge = RiskBadge("medium")
        self._risk_high_badge = RiskBadge("high")
        self._risk_summary_badges = (
            self._risk_low_badge,
            self._risk_med_badge,
            self._risk_high_badge,
        )
        for b in self._risk_summary_badges:
            badge_row.addWidget(b)
        badge_row.addStretch(1)
        risk_card.body_layout.addLayout(badge_row)
        row2.addWidget(risk_card, 1)
        ws.addLayout(row2)

        # Row 3: Recent Financial Activity
        recent_card = SectionCard(
            "Recent Transactions",
            "Latest effective ledger activity within selected scope",
        )
        recent_card.add_header_widget(
            self._make_drill_button("Financials", "financials", "Open Financials page")
        )
        self._recent_table: DataTable[Transaction] = DataTable(
            columns=[
                ColumnDef(
                    key="date",
                    header="Date",
                    display=lambda tx: format_date_human(tx.occurred_on),
                    sort_value=lambda tx: tx.occurred_on,
                ),
                ColumnDef(
                    key="enterprise",
                    header="Enterprise",
                    display=lambda tx: self._ent_names.get(tx.enterprise_id, tx.enterprise_id),
                ),
                ColumnDef(
                    key="type",
                    header="Type",
                    display=lambda tx: humanize_label(tx.tx_type.value),
                ),
                ColumnDef(
                    key="category",
                    header="Category",
                    display=lambda tx: tx.category or "\u2014",
                ),
                ColumnDef(
                    key="description",
                    header="Description",
                    display=lambda tx: tx.description or "\u2014",
                    stretch=True,
                ),
                ColumnDef(
                    key="amount",
                    header="Amount",
                    display=lambda tx: format_currency(tx.amount_minor, tx.currency),
                    sort_value=lambda tx: tx.amount_minor,
                    alignment=Qt.AlignmentFlag.AlignRight,
                    foreground=lambda tx, p: (
                        p.success.hex()
                        if tx.tx_type in {TransactionType.INCOME, TransactionType.LOAN_DISBURSEMENT}
                        else p.danger.hex()
                        if tx.tx_type in {TransactionType.EXPENSE, TransactionType.REPAYMENT}
                        else p.text_primary.hex()
                    ),
                    tabular_numerals=True,
                ),
            ],
            empty_icon="financials",
            empty_title="No recent transactions",
            empty_message="Record transactions in Financials to populate recent activity.",
            accessible_name="Recent transactions table",
        )
        self._recent_table.setMinimumHeight(220)
        self._recent_table.row_activated.connect(lambda _tx: self.navigate_requested.emit("financials"))
        recent_card.body_layout.addWidget(self._recent_table)
        ws.addWidget(recent_card)

        self._currency = "INR"
        self._kpi_container.hide()
        self._page_container.add_widget(self._kpi_container)

    def _on_refresh_clicked(self) -> None:
        self._populate_enterprise_filter()
        self.refresh()

    def _on_date_range_changed(self, _from_iso: object, _to_iso: object) -> None:
        if self._date_picker.is_valid:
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
            self._ent_combo.addItem(f"{ent.code} \u2014 {ent.name}", ent.id)
            if ent.id == current:
                selected_idx = idx
        self._ent_combo.setCurrentIndex(selected_idx)
        self._ent_combo.blockSignals(False)

    def refresh(self) -> None:
        if self._services is None or self._actor is None:
            self._state_banner.hide()
            self._kpi_container.hide()
            self._empty.show()
            return

        selected_ent_id = str(self._ent_combo.currentData() or "") or None
        from_date = self._date_picker.from_date
        to_date = self._date_picker.to_date

        try:
            ds = self._services.analytics.build_dashboard_summary(
                self._actor,
                enterprise_id=selected_ent_id,
                from_date=from_date,
                to_date=to_date,
            )
        except AuthorizationError:
            self._kpi_container.hide()
            self._empty.hide()
            self._state_banner.set_tone(
                "warning",
                "Dashboard access is restricted for your current role. "
                "Contact an administrator if you require portfolio read permissions.",
            )
            self._state_banner.show()
            return
        except Exception as exc:
            self._kpi_container.hide()
            self._empty.hide()
            self._state_banner.set_tone(
                "danger",
                f"Unable to load dashboard summary: {exc}",
            )
            self._state_banner.show()
            return

        if ds.scoped_enterprise_count == 0:
            self._state_banner.hide()
            self._kpi_container.hide()
            self._empty.show()
            return

        total_income = ds.total_income_minor
        total_expense = ds.total_expense_minor
        total_disbursed = ds.total_loan_disbursed_minor
        total_repaid = ds.total_loan_repaid_minor
        net_cash_flow = ds.net_cash_flow_minor
        outstanding_loans = ds.outstanding_loan_minor
        active_count = ds.active_enterprise_count
        archived_count = ds.archived_enterprise_count
        currency = ds.currency
        can_fin = ds.can_read_financials
        self._currency = currency
        self._ent_names = dict(ds.enterprise_names)

        self._empty.hide()
        self._kpi_container.show()
        if not can_fin:
            self._state_banner.set_tone(
                "warning",
                "Financial read permission is restricted. Monetary totals are shown as Restricted.",
            )
            self._state_banner.show()
        else:
            self._state_banner.hide()

        # Populate KPI cards using exact integer minor-unit FinancialValue API
        self._cards["active_enterprises"].set_value(
            f"{active_count} / {ds.scoped_enterprise_count}",
            hint=f"{archived_count} archived" if archived_count else "All active or inactive",
        )
        self._cards["total_income"].set_financial_value(
            total_income if can_fin else None,
            currency,
            semantic=True,
            unavailable_text="Restricted",
            hint=f"{ds.income_tx_count} income entries" if can_fin else "Permission required",
        )
        self._cards["total_expense"].set_financial_value(
            total_expense if can_fin else None,
            currency,
            unavailable_text="Restricted",
            hint=f"{ds.expense_tx_count} expense entries" if can_fin else "Permission required",
        )
        margin_hint = (
            f"Operating margin: {(net_cash_flow / total_income) * 100:.1f}%"
            if (can_fin and total_income > 0)
            else ("Permission required" if not can_fin else "No income in selected range")
        )
        self._cards["net_cash_flow"].set_tone("success" if (not can_fin or net_cash_flow >= 0) else "danger")
        self._cards["net_cash_flow"].set_financial_value(
            net_cash_flow if can_fin else None,
            currency,
            semantic=True,
            unavailable_text="Restricted",
            hint=margin_hint,
        )
        self._cards["outstanding_loans"].set_financial_value(
            outstanding_loans if can_fin else None,
            currency,
            unavailable_text="Restricted",
            hint=(
                f"Repaid: {format_currency(total_repaid, currency)}"
                if (can_fin and total_disbursed > 0)
                else ("Permission required" if not can_fin else "No loan disbursements")
            ),
        )
        high_risk = ds.risk_high_count
        self._cards["high_risk"].set_tone("danger" if high_risk > 0 else "success")
        self._cards["high_risk"].set_value(
            str(high_risk),
            hint=(
                f"Low: {ds.risk_low_count} \u00b7 "
                f"Med: {ds.risk_medium_count} \u00b7 "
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
        elif can_fin and net_cash_flow < 0:
            self._insight_banner.set_tone(
                "danger",
                f"Expenses exceed income by {format_currency(abs(net_cash_flow), currency)} "
                "across the selected period. Review recent expenses in Financials.",
            )
        elif can_fin and total_income > 0:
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

        # Charts (built-in Phase D2 empty states handle zero-bucket rendering cleanly)
        labels = [_month_label(b.period) for b in ds.monthly_flows]
        inc_vals = [b.income_minor for b in ds.monthly_flows]
        exp_vals = [b.expense_minor for b in ds.monthly_flows]
        net_vals = [b.income_minor - b.expense_minor for b in ds.monthly_flows]
        self._inc_exp_chart.set_data(labels, inc_vals, exp_vals, currency=currency)
        self._trend_chart.set_data(labels, net_vals, currency=currency)

        self._risk_counts = (ds.risk_low_count, ds.risk_medium_count, high_risk)
        self._risk_chart.set_counts(
            low=ds.risk_low_count,
            medium=ds.risk_medium_count,
            high=high_risk,
        )
        self._sync_risk_legend_badges()

        # Populate DataTable snapshots (zero SQL on theme repaint or sorting)
        self._perf_table.set_rows(ds.performance_rows)
        self._recent_table.set_rows(ds.recent_transactions)

    def _sync_risk_legend_badges(self) -> None:
        low, med, high = self._risk_counts
        self._risk_low_badge._label.setText(f"Low \u00b7 {low}")
        self._risk_low_badge.setToolTip(f"Low risk enterprises: {low}")
        self._risk_low_badge.setAccessibleName(f"Low risk: {low} enterprises")
        self._risk_med_badge._label.setText(f"Medium \u00b7 {med}")
        self._risk_med_badge.setToolTip(f"Medium risk enterprises: {med}")
        self._risk_med_badge.setAccessibleName(f"Medium risk: {med} enterprises")
        self._risk_high_badge._label.setText(f"High \u00b7 {high}")
        self._risk_high_badge.setToolTip(f"High risk enterprises: {high}")
        self._risk_high_badge.setAccessibleName(f"High risk: {high} enterprises")
