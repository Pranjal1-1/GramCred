"""GramCred page header component.

Provides consistent page titles with optional subtitle
and action buttons area.
"""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from gramcred.presentation.design_system.tokens import SPACING


class PageHeader(QWidget):
    """Reusable page header with title, subtitle, and action area."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._setup_ui(title, subtitle)

    def _setup_ui(self, title: str, subtitle: str) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, SPACING.md)
        outer.setSpacing(SPACING.md)

        self._title_block = QVBoxLayout()
        self._title_block.setSpacing(SPACING.xxs)

        self._title = QLabel(title)
        self._title.setObjectName("PageTitle")
        self._title_block.addWidget(self._title)

        self._subtitle: QLabel | None = None
        if subtitle:
            self._subtitle = QLabel(subtitle)
            self._subtitle.setObjectName("PageSubtitle")
            self._title_block.addWidget(self._subtitle)

        outer.addLayout(self._title_block)
        outer.addStretch()

        # Actions container (for buttons etc.)
        self._actions = QHBoxLayout()
        self._actions.setSpacing(SPACING.sm)
        outer.addLayout(self._actions)

    def set_title(self, text: str) -> None:
        """Update the page title."""
        self._title.setText(text)

    def set_subtitle(self, text: str) -> None:
        """Update or create the subtitle."""
        if self._subtitle is not None:
            self._subtitle.setText(text)
        elif text:
            self._subtitle = QLabel(text)
            self._subtitle.setObjectName("PageSubtitle")
            self._title_block.addWidget(self._subtitle)

    def add_action(self, widget: QWidget) -> None:
        """Add an action widget (button, etc.) to the header."""
        self._actions.addWidget(widget)
