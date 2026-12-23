"""GramCred Dashboard page.

The first screen users see. In Milestone 1 this is a placeholder
with an empty state, to be replaced with real widgets in later milestones.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.tokens import SPACING


class DashboardPage(QWidget):
    """Dashboard page — overview of enterprise portfolio health.

    Signals:
        add_enterprise_requested: Emitted when the user clicks the CTA button.
    """

    add_enterprise_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        # Page header
        header = PageHeader(
            title="Dashboard",
            subtitle="Enterprise portfolio overview",
        )
        layout.addWidget(header)

        # Empty state (placeholder until data modules are built)
        empty = EmptyState(
            icon_char="\u2302",
            title="Welcome to GramCred",
            message=(
                "Your financial intelligence dashboard will appear here once you "
                "add your first enterprise. Start by creating an enterprise in "
                "the Enterprises section."
            ),
            action_label="Add Enterprise",
        )
        empty.action_requested.connect(self.add_enterprise_requested.emit)
        layout.addWidget(empty, 1)
