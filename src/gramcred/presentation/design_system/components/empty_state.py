"""GramCred empty state component.

Displayed when a page/section has no data to show.
Provides a clear call-to-action to guide the user.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from gramcred.presentation.design_system.tokens import SPACING, TYPOGRAPHY


class EmptyState(QWidget):
    """Empty state placeholder with icon, message, and optional CTA button.

    Signals:
        action_requested: Emitted when the CTA button is clicked.
    """

    action_requested = Signal()

    def __init__(
        self,
        icon_char: str = "\u2609",
        title: str = "No data yet",
        message: str = "Get started by adding your first entry.",
        action_label: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._setup_ui(icon_char, title, message, action_label)

    def _setup_ui(
        self,
        icon_char: str,
        title: str,
        message: str,
        action_label: str,
    ) -> None:
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(SPACING.md)

        # Large icon
        icon = QLabel(icon_char)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_3xl * 2}px; "
            f"color: rgba(128, 128, 128, 0.3);"
        )
        layout.addWidget(icon)

        # Title
        title_label = QLabel(title)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label.setObjectName("PageTitle")
        title_label.setStyleSheet(f"font-size: {TYPOGRAPHY.size_lg}px;")
        layout.addWidget(title_label)

        # Message
        msg_label = QLabel(message)
        msg_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        msg_label.setObjectName("SecondaryLabel")
        msg_label.setWordWrap(True)
        msg_label.setMaximumWidth(420)
        layout.addWidget(msg_label)

        # CTA button (optional)
        if action_label:
            layout.addSpacing(SPACING.sm)
            btn = QPushButton(action_label)
            btn.setObjectName("PrimaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(self.action_requested.emit)
            layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignCenter)
