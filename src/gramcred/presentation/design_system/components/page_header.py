"""GramCred reusable page header component with consistent hierarchy."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from gramcred.presentation.design_system.tokens import SPACING


class PageHeader(QWidget):
    """Reusable page header with title, optional subtitle, and aligned action bar."""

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
        outer.setContentsMargins(0, 0, 0, SPACING.sm)
        outer.setSpacing(SPACING.md)

        self._title_block = QVBoxLayout()
        self._title_block.setContentsMargins(0, 0, 0, 0)
        self._title_block.setSpacing(SPACING.xxs)

        self._title = QLabel(title)
        self._title.setObjectName("PageTitle")
        self._title_block.addWidget(self._title)

        self._subtitle: QLabel | None = None
        if subtitle:
            self._subtitle = QLabel(subtitle)
            self._subtitle.setObjectName("PageSubtitle")
            self._subtitle.setWordWrap(True)
            self._title_block.addWidget(self._subtitle)

        outer.addLayout(self._title_block, 1)

        self._actions = QHBoxLayout()
        self._actions.setContentsMargins(0, 0, 0, 0)
        self._actions.setSpacing(SPACING.sm)
        self._actions.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(self._actions)

    def set_title(self, text: str) -> None:
        self._title.setText(text)

    def set_subtitle(self, text: str) -> None:
        if self._subtitle is not None:
            self._subtitle.setText(text)
        elif text:
            self._subtitle = QLabel(text)
            self._subtitle.setObjectName("PageSubtitle")
            self._subtitle.setWordWrap(True)
            self._title_block.addWidget(self._subtitle)

    def add_action(self, widget: QWidget) -> None:
        self._actions.addWidget(widget)
