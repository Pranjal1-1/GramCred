"""GramCred empty state component using crisp vector SVG icons."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from gramcred.presentation.design_system.icons import render_icon_pixmap
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    TYPOGRAPHY,
    ColorPalette,
)

# Backward-compatible mapping from legacy unicode icons to SVG icon names.
_UNICODE_TO_SVG: dict[str, str] = {
    "\u2302": "dashboard",
    "\u2616": "enterprises",
    "\u00a4": "financials",
    "\u2197": "forecasting",
    "\u26a0": "risk",
    "\u2637": "reports",
    "\u2750": "documents",
    "\u2609": "knowledge",
    "\u2692": "admin",
}


class EmptyState(QWidget):
    """Centered empty state card with SVG icon, clear copy, and optional CTA."""

    action_requested = Signal()

    def __init__(
        self,
        icon_char: str = "info",
        title: str = "No data yet",
        message: str = "Get started by adding your first entry.",
        action_label: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = _UNICODE_TO_SVG.get(icon_char, icon_char if icon_char.isascii() else "info")
        self._palette: ColorPalette = LIGHT_PALETTE
        self._setup_ui(title, message, action_label)
        self.apply_theme(self._palette)

    def _setup_ui(
        self,
        title: str,
        message: str,
        action_label: str,
    ) -> None:
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(SPACING.md)

        self._icon_box = QLabel()
        self._icon_box.setFixedSize(56, 56)
        self._icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._icon_box, alignment=Qt.AlignmentFlag.AlignCenter)

        self._title_label = QLabel(title)
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_label.setObjectName("SectionTitle")
        self._title_label.setStyleSheet(f"font-size: {TYPOGRAPHY.size_lg}px;")
        layout.addWidget(self._title_label)

        self._msg_label = QLabel(message)
        self._msg_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._msg_label.setObjectName("SecondaryLabel")
        self._msg_label.setWordWrap(True)
        self._msg_label.setMaximumWidth(440)
        layout.addWidget(self._msg_label, alignment=Qt.AlignmentFlag.AlignCenter)

        self._action_btn: QPushButton | None = None
        if action_label:
            layout.addSpacing(SPACING.xs)
            btn = QPushButton(action_label)
            btn.setObjectName("PrimaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(self.action_requested.emit)
            self._action_btn = btn
            layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignCenter)

    def set_content(
        self,
        title: str,
        message: str,
        *,
        show_action: bool = True,
    ) -> None:
        """Update empty-state copy and CTA visibility cleanly."""
        self._title_label.setText(title)
        self._msg_label.setText(message)
        if self._action_btn is not None:
            self._action_btn.setVisible(show_action)

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._icon_box.setPixmap(
            render_icon_pixmap(self._icon_name, palette.primary.hex(), size=26)
        )
        self._icon_box.setStyleSheet(
            f"background-color: {palette.primary_subtle.hex()}; "
            f"border: 1px solid {palette.primary_border.hex()}; "
            "border-radius: 14px;"
        )
