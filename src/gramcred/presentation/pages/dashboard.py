"""GramCred Dashboard page with live portfolio KPI cards and empty-state fallback."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QVBoxLayout, QWidget

from gramcred.domain.entities.financial import minor_to_decimal
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.tokens import SPACING

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


def _fmt_money(amount_minor: int, currency: str = "INR") -> str:
    return f"{currency} {minor_to_decimal(amount_minor):,.2f}"


class _MetricCard(QFrame):
    """Reusable token-styled KPI card."""

    def __init__(self, label: str, value: str = "0", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("MetricCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.base, SPACING.md, SPACING.base, SPACING.md)
        layout.setSpacing(SPACING.xs)
        self._label = QLabel(label)
        self._label.setObjectName("MetricLabel")
        self._value = QLabel(value)
        self._value.setObjectName("MetricValue")
        layout.addWidget(self._label)
        layout.addWidget(self._value)

    def set_value(self, value: str) -> None:
        self._value.setText(value)


class DashboardPage(QWidget):
    """Dashboard page — overview of enterprise portfolio health."""

    add_enterprise_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._cards: dict[str, _MetricCard] = {}
        self._setup_ui()

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        """Bind application services and refresh portfolio metrics."""
        self._services = services
        self._actor = actor
        self.refresh()

    def apply_theme(self, _palette: object) -> None:
        """Theme hook called by MainWindow when the active palette switches."""
        if hasattr(self._empty, "apply_theme"):
            from gramcred.presentation.design_system.tokens import ColorPalette

            if isinstance(_palette, ColorPalette):
                self._empty.apply_theme(_palette)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        header = PageHeader(
            title="Dashboard",
            subtitle="Enterprise portfolio overview",
        )
        layout.addWidget(header)

        self._kpi_container = QWidget()
        grid = QGridLayout(self._kpi_container)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(SPACING.md)

        card_defs = [
            ("active_enterprises", "Active Enterprises", 0, 0),
            ("total_income", "Total Income", 0, 1),
            ("total_expense", "Total Expense", 0, 2),
            ("net_cash_flow", "Net Cash Flow", 1, 0),
            ("outstanding_loans", "Outstanding Loans", 1, 1),
            ("high_risk", "High-Risk Enterprises", 1, 2),
        ]
        for key, title, row, col in card_defs:
            card = _MetricCard(title, "-")
            self._cards[key] = card
            grid.addWidget(card, row, col)

        self._kpi_container.hide()
        layout.addWidget(self._kpi_container)

        self._empty = EmptyState(
            icon_char="\u2302",
            title="Welcome to GramCred",
            message=(
                "Your financial intelligence dashboard will appear here once you "
                "add your first enterprise. Start by creating an enterprise in "
                "the Enterprises section."
            ),
            action_label="Add Enterprise",
        )
        self._empty.action_requested.connect(self.add_enterprise_requested.emit)
        layout.addWidget(self._empty, 1)
        self._spacer = QWidget()
        layout.addWidget(self._spacer, 1)
        self._spacer.hide()

    def refresh(self) -> None:
        if self._services is None or self._actor is None:
            self._kpi_container.hide()
            self._spacer.hide()
            self._empty.show()
            return

        try:
            snap = self._services.analytics.build_portfolio_snapshot(self._actor)
        except AuthorizationError:
            self._kpi_container.hide()
            self._spacer.hide()
            self._empty.show()
            return

        if snap.total_enterprises == 0:
            self._kpi_container.hide()
            self._spacer.hide()
            self._empty.show()
            return

        self._empty.hide()
        self._kpi_container.show()
        self._spacer.show()
        self._cards["active_enterprises"].set_value(
            f"{snap.active_enterprises} / {snap.total_enterprises}"
        )
        self._cards["total_income"].set_value(_fmt_money(snap.total_income_minor, snap.currency))
        self._cards["total_expense"].set_value(_fmt_money(snap.total_expense_minor, snap.currency))
        self._cards["net_cash_flow"].set_value(_fmt_money(snap.net_cash_flow_minor, snap.currency))
        self._cards["outstanding_loans"].set_value(
            _fmt_money(snap.total_outstanding_loan_minor, snap.currency)
        )
        self._cards["high_risk"].set_value(str(snap.risk_high_count))
