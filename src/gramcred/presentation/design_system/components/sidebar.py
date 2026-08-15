"""GramCred sidebar navigation component.

Provides the main application navigation with collapsible support,
active state tracking, and keyboard accessibility.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal, QSize, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from gramcred.presentation.design_system.tokens import (
    CONTROLS,
    SPACING,
    TYPOGRAPHY,
)


@dataclass
class NavItem:
    """Navigation item definition."""

    key: str
    label: str
    icon_char: str = ""  # Unicode icon placeholder
    section: str = ""  # Grouping header
    enabled: bool = True
    future: bool = False  # Greyed out "coming soon"


# Main navigation items per docs/05_UI_UX_SPECIFICATION.md
NAV_ITEMS: list[NavItem] = [
    NavItem(key="dashboard", label="Dashboard", icon_char="\u2302"),
    NavItem(key="enterprises", label="Enterprises", icon_char="\u2616"),
    NavItem(key="financials", label="Financials", icon_char="\u00a4"),
    NavItem(key="forecasting", label="Forecasting", icon_char="\u2197"),
    NavItem(key="risk", label="Risk", icon_char="\u26a0"),
    NavItem(key="analytics", label="Analytics", icon_char="\u2261"),
    NavItem(key="reports", label="Reports", icon_char="\u2637"),
    NavItem(key="documents", label="Documents", icon_char="\u2750"),
    NavItem(key="knowledge", label="Knowledge", icon_char="\u2609", future=True),
    NavItem(key="ai", label="AI Assistant", icon_char="\u2604", future=True),
    NavItem(key="admin", label="Administration", icon_char="\u2699"),
    NavItem(key="settings", label="Settings", icon_char="\u2638"),
]


class SidebarButton(QPushButton):
    """Individual navigation button in the sidebar."""

    def __init__(self, item: NavItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.nav_item = item
        self.setObjectName("SidebarItem")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._active = False

        # Build label with icon
        display = f"  {item.icon_char}   {item.label}" if item.icon_char else f"      {item.label}"
        self.setText(display)

        if item.future:
            self.setEnabled(False)
            self.setToolTip(f"{item.label} — coming in a future release")

        self.setMinimumHeight(CONTROLS.height_lg)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    @property
    def active(self) -> bool:
        return self._active

    @active.setter
    def active(self, value: bool) -> None:
        self._active = value
        self.setProperty("active", value)
        # Force style recalculation
        self.style().unpolish(self)
        self.style().polish(self)


class Sidebar(QWidget):
    """Main application sidebar with navigation items.

    Emits `navigation_requested` with the NavItem key when a user
    clicks a navigation entry.
    """

    navigation_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self._buttons: dict[str, SidebarButton] = {}
        self._active_key: str = "dashboard"

        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.sm, SPACING.md, SPACING.sm, SPACING.sm)
        layout.setSpacing(SPACING.xxs)

        # App brand / title
        brand = QLabel("GramCred")
        brand.setStyleSheet(
            f"color: white; font-size: {TYPOGRAPHY.size_lg}px; "
            f"font-weight: {TYPOGRAPHY.weight_bold}; padding: {SPACING.sm}px {SPACING.md}px;"
        )
        layout.addWidget(brand)
        layout.addSpacing(SPACING.md)

        # Navigation scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        nav_container = QWidget()
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(SPACING.xxs)

        for item in NAV_ITEMS:
            btn = SidebarButton(item)
            btn.clicked.connect(lambda checked=False, k=item.key: self._on_nav_click(k))
            self._buttons[item.key] = btn
            nav_layout.addWidget(btn)

        nav_layout.addStretch()
        scroll.setWidget(nav_container)
        layout.addWidget(scroll, 1)

        # Version label at bottom
        version_label = QLabel("v0.1.0-dev")
        version_label.setStyleSheet(
            f"color: rgba(255,255,255,0.3); font-size: {TYPOGRAPHY.size_xs}px; "
            f"padding: {SPACING.xs}px {SPACING.md}px;"
        )
        layout.addWidget(version_label)

        # Set initial active
        self._update_active("dashboard")

    def _on_nav_click(self, key: str) -> None:
        """Handle navigation button click."""
        self._update_active(key)
        self.navigation_requested.emit(key)

    def _update_active(self, key: str) -> None:
        """Update the active navigation state."""
        for k, btn in self._buttons.items():
            btn.active = k == key
        self._active_key = key

    def set_active(self, key: str) -> None:
        """Programmatically set the active navigation item."""
        if key in self._buttons:
            self._update_active(key)
