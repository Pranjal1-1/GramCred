"""GramCred top bar component.

Provides the application top bar with page context,
search placeholder, sync status indicator, theme toggle, and user area.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from gramcred.presentation.design_system.tokens import CONTROLS, SPACING, TYPOGRAPHY


class TopBar(QWidget):
    """Application top bar with contextual controls.

    Signals:
        theme_toggle_requested: Emitted when the theme toggle is clicked.
        search_requested: Emitted when the search field is activated.
    """

    theme_toggle_requested = Signal()
    search_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setFixedHeight(CONTROLS.topbar_height)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACING.base, 0, SPACING.base, 0)
        layout.setSpacing(SPACING.md)

        # Page breadcrumb / context area (left side)
        self._context_label = QLabel("Dashboard")
        self._context_label.setObjectName("SecondaryLabel")
        self._context_label.setStyleSheet(f"font-size: {TYPOGRAPHY.size_sm}px;")
        layout.addWidget(self._context_label)

        layout.addStretch()

        # Search button (placeholder — full search in later milestone)
        search_btn = QPushButton("\u2315  Search")
        search_btn.setObjectName("SecondaryButton")
        search_btn.setToolTip("Search (Ctrl+K)")
        search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_btn.setFixedHeight(CONTROLS.height_sm)
        search_btn.clicked.connect(self.search_requested.emit)
        layout.addWidget(search_btn)

        # Sync status indicator
        self._sync_label = QLabel("\u25cf Offline")
        self._sync_label.setObjectName("MutedLabel")
        self._sync_label.setStyleSheet(f"font-size: {TYPOGRAPHY.size_xs}px;")
        self._sync_label.setToolTip("Sync status — offline mode")
        layout.addWidget(self._sync_label)

        # Theme toggle
        self._theme_btn = QPushButton("\u263d")
        self._theme_btn.setObjectName("SecondaryButton")
        self._theme_btn.setToolTip("Toggle dark/light theme (Ctrl+Shift+T)")
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.setFixedSize(CONTROLS.height_sm, CONTROLS.height_sm)
        self._theme_btn.clicked.connect(self.theme_toggle_requested.emit)
        layout.addWidget(self._theme_btn)

    def set_context(self, text: str) -> None:
        """Update the breadcrumb / context text."""
        self._context_label.setText(text)

    def set_sync_status(self, status: str, is_online: bool = False) -> None:
        """Update the sync status indicator."""
        indicator = "\u25cf" if is_online else "\u25cb"
        self._sync_label.setText(f"{indicator} {status}")
        self._sync_label.setToolTip(f"Sync status — {status.lower()}")

    def set_theme_icon(self, is_dark: bool) -> None:
        """Update the theme toggle icon."""
        self._theme_btn.setText("\u2600" if is_dark else "\u263d")
