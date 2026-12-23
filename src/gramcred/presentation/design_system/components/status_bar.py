"""GramCred status bar component.

Shows application state at a glance: connection status,
database status, and version information.
"""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from gramcred import __app_name__, __version__
from gramcred.presentation.design_system.tokens import CONTROLS, SPACING


class StatusBar(QWidget):
    """Application status bar displayed at the bottom of the window."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusBar")
        self.setFixedHeight(CONTROLS.statusbar_height)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACING.md, 0, SPACING.md, 0)
        layout.setSpacing(SPACING.base)

        # Connection status
        self._conn_label = QLabel("\u25cb Offline")
        self._conn_label.setObjectName("StatusBarLabel")
        layout.addWidget(self._conn_label)

        # Database status
        self._db_label = QLabel("\u2713 Database ready")
        self._db_label.setObjectName("StatusBarLabel")
        layout.addWidget(self._db_label)

        layout.addStretch()

        # Version
        self._version_label = QLabel(f"{__app_name__} v{__version__}")
        self._version_label.setObjectName("StatusBarLabel")
        layout.addWidget(self._version_label)

    def set_connection_status(self, online: bool) -> None:
        """Update the connection indicator."""
        if online:
            self._conn_label.setText("\u25cf Online")
        else:
            self._conn_label.setText("\u25cb Offline")

    def set_database_status(self, ok: bool, message: str = "") -> None:
        """Update the database status indicator."""
        if ok:
            self._db_label.setText("\u2713 Database ready")
        else:
            self._db_label.setText(f"\u2717 {message or 'Database error'}")

    def set_message(self, text: str) -> None:
        """Show a temporary status message."""
        self._db_label.setText(text)
