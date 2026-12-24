"""GramCred status bar component with styled background and health indicators."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from gramcred import __app_name__, __version__
from gramcred.presentation.design_system.icons import render_icon_pixmap
from gramcred.presentation.design_system.tokens import (
    CONTROLS,
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)


class StatusBar(QFrame):
    """Application status bar showing offline/online state, DB integrity, and version."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(CONTROLS.statusbar_height)
        self._palette: ColorPalette = LIGHT_PALETTE
        self._db_ok = True
        self._setup_ui()
        self.apply_theme(self._palette)

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACING.base, 0, SPACING.base, 0)
        layout.setSpacing(SPACING.md)

        self._conn_dot = QLabel("\u25cf")
        self._conn_dot.setStyleSheet("font-size: 9px;")
        layout.addWidget(self._conn_dot)

        self._conn_label = QLabel("Offline mode")
        self._conn_label.setObjectName("StatusBarLabel")
        layout.addWidget(self._conn_label)

        sep1 = QLabel("|")
        sep1.setObjectName("StatusBarLabel")
        layout.addWidget(sep1)

        self._db_icon = QLabel()
        self._db_icon.setFixedSize(12, 12)
        layout.addWidget(self._db_icon)

        # Keep ``_db_label`` attribute name for existing test compatibility.
        self._db_label = QLabel("Database ready")
        self._db_label.setObjectName("StatusBarLabel")
        layout.addWidget(self._db_label)

        layout.addStretch()

        self._enc_label = QLabel("Encrypted vault active")
        self._enc_label.setObjectName("StatusBarLabel")
        layout.addWidget(self._enc_label)

        sep2 = QLabel("|")
        sep2.setObjectName("StatusBarLabel")
        layout.addWidget(sep2)

        self._version_label = QLabel(f"{__app_name__} v{__version__}")
        self._version_label.setObjectName("StatusBarLabel")
        layout.addWidget(self._version_label)

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._conn_dot.setStyleSheet(
            f"font-size: 9px; color: {palette.status_offline.hex()};"
        )
        icon_name = "check" if self._db_ok else "alert"
        color = palette.success.hex() if self._db_ok else palette.danger.hex()
        self._db_icon.setPixmap(render_icon_pixmap(icon_name, color, size=12))

    def set_connection_status(self, online: bool) -> None:
        color = (
            self._palette.status_online.hex()
            if online
            else self._palette.status_offline.hex()
        )
        self._conn_dot.setStyleSheet(f"font-size: 9px; color: {color};")
        self._conn_label.setText("Online" if online else "Offline mode")

    def set_database_status(self, ok: bool, message: str = "") -> None:
        self._db_ok = ok
        self.apply_theme(self._palette)
        if ok:
            self._db_label.setText(message or "Database ready")
        else:
            self._db_label.setText(message or "Database error")

    def set_message(self, text: str) -> None:
        self._db_label.setText(text)
