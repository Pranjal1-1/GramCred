"""GramCred reusable page header component with consistent hierarchy."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from gramcred.presentation.design_system.tokens import SPACING


class PageHeader(QWidget):
    """Reusable page header with optional eyebrow, title, subtitle, and aligned actions."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        parent: QWidget | None = None,
        *,
        eyebrow: str = "",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PageHeader")
        self.setAccessibleName(title)
        self._eyebrow: QLabel | None = None
        self._subtitle: QLabel | None = None
        self._setup_ui(title, subtitle, eyebrow)

    def _setup_ui(self, title: str, subtitle: str, eyebrow: str) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, SPACING.sm)
        outer.setSpacing(SPACING.md)

        self._title_block = QVBoxLayout()
        self._title_block.setContentsMargins(0, 0, 0, 0)
        self._title_block.setSpacing(SPACING.xxs)

        if eyebrow:
            self._eyebrow = self._create_eyebrow_label(eyebrow)
            self._title_block.addWidget(self._eyebrow)

        self._title = QLabel(title)
        self._title.setObjectName("PageTitle")
        self._title.setAccessibleName("Page title")
        self._title.setWordWrap(True)
        self._title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._title_block.addWidget(self._title)

        if subtitle:
            self._subtitle = self._create_subtitle_label(subtitle)
            self._title_block.addWidget(self._subtitle)

        outer.addLayout(self._title_block, 1)

        self._actions = QHBoxLayout()
        self._actions.setContentsMargins(0, 0, 0, 0)
        self._actions.setSpacing(SPACING.sm)
        self._actions.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(self._actions)

    @staticmethod
    def _create_eyebrow_label(text: str) -> QLabel:
        label = QLabel(text.upper())
        label.setObjectName("PageEyebrow")
        label.setAccessibleName("Page section")
        label.setWordWrap(True)
        return label

    @staticmethod
    def _create_subtitle_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("PageSubtitle")
        label.setAccessibleName("Page description")
        label.setWordWrap(True)
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        return label

    def set_eyebrow(self, text: str) -> None:
        """Set or hide the optional uppercase eyebrow context label."""
        clean = text.strip()
        if not clean:
            if self._eyebrow is not None:
                self._eyebrow.setVisible(False)
                self._eyebrow.setText("")
            return
        if self._eyebrow is not None:
            self._eyebrow.setText(clean.upper())
            self._eyebrow.setVisible(True)
        else:
            self._eyebrow = self._create_eyebrow_label(clean)
            self._title_block.insertWidget(0, self._eyebrow)

    def set_title(self, text: str) -> None:
        self._title.setText(text)
        self.setAccessibleName(text)

    def set_subtitle(self, text: str) -> None:
        clean = text.strip()
        if not clean:
            if self._subtitle is not None:
                self._subtitle.setVisible(False)
                self._subtitle.setText("")
            return
        if self._subtitle is not None:
            self._subtitle.setText(clean)
            self._subtitle.setVisible(True)
        else:
            self._subtitle = self._create_subtitle_label(clean)
            self._title_block.addWidget(self._subtitle)

    def add_action(self, widget: QWidget) -> None:
        self._actions.addWidget(widget)
