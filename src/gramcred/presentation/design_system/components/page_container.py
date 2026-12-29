"""Reusable opt-in page container for consistent GramCred workspace rhythm.

Provides standardized margins, vertical spacing, optional horizontal width
constraint, and optional vertical scrolling without introducing nested cards,
database access, business logic, or navigation ownership.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLayout,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gramcred.presentation.design_system.tokens import LIGHT_PALETTE, SPACING, ColorPalette

DEFAULT_MARGINS: tuple[int, int, int, int] = (
    SPACING.xl,
    SPACING.lg,
    SPACING.xl,
    SPACING.lg,
)
DEFAULT_SCROLLABLE_MARGINS: tuple[int, int, int, int] = (
    SPACING.xl,
    SPACING.lg,
    SPACING.xl,
    SPACING.xl,
)


class PageContainer(QWidget):
    """Consistent outer page layout matching GramCred's Calm Precision spacing grid.

    Defaults to ``scrollable=False`` so table- and splitter-based screens avoid
    nested scrollbars. Pass ``scrollable=True`` for long vertical content pages.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        scrollable: bool = False,
        max_width: int | None = None,
        spacing: int = SPACING.base,
        margins: tuple[int, int, int, int] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PageContainer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._scrollable = scrollable
        self._max_width = max_width
        self._palette: ColorPalette = LIGHT_PALETTE

        resolved_margins = margins or (
            DEFAULT_SCROLLABLE_MARGINS if scrollable else DEFAULT_MARGINS
        )
        self._setup_ui(spacing, resolved_margins)

    def _setup_ui(self, spacing: int, margins: tuple[int, int, int, int]) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._content_widget = QWidget()
        self._content_widget.setObjectName("PageContainerContent")
        self._content_widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._content_widget.setMinimumWidth(0)
        self._content_widget.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred if self._scrollable else QSizePolicy.Policy.Expanding,
        )

        self._content_layout = QVBoxLayout(self._content_widget)
        self._content_layout.setContentsMargins(*margins)
        self._content_layout.setSpacing(spacing)

        # Optional width-limiting wrapper sits inside the scroll area or root layout.
        self._width_host: QWidget | None = None
        if self._max_width is not None:
            self._width_host = self._wrap_for_max_width(self._content_widget, self._max_width)
            target: QWidget = self._width_host
        else:
            target = self._content_widget

        self._scroll_area: QScrollArea | None = None
        if self._scrollable:
            scroll = QScrollArea()
            scroll.setObjectName("PageContainerScroll")
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            scroll.viewport().setAutoFillBackground(False)
            scroll.setWidget(target)
            self._scroll_area = scroll
            root.addWidget(scroll, 1)
        else:
            root.addWidget(target, 1)

    @staticmethod
    def _wrap_for_max_width(content: QWidget, max_width: int) -> QWidget:
        content.setMaximumWidth(max_width)
        host = QWidget()
        host.setObjectName("PageContainerContent")
        host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(content, 1)
        row.addStretch(0)
        return host

    @property
    def is_scrollable(self) -> bool:
        return self._scrollable

    @property
    def max_width(self) -> int | None:
        return self._max_width

    @property
    def content_widget(self) -> QWidget:
        return self._content_widget

    @property
    def content_layout(self) -> QVBoxLayout:
        return self._content_layout

    @property
    def scroll_area(self) -> QScrollArea | None:
        return self._scroll_area

    def add_widget(self, widget: QWidget, stretch: int = 0) -> None:
        self._content_layout.addWidget(widget, stretch)

    def insert_widget(self, index: int, widget: QWidget, stretch: int = 0) -> None:
        self._content_layout.insertWidget(index, widget, stretch)

    def remove_widget(self, widget: QWidget) -> None:
        """Detach ``widget`` from the content layout without deleting it."""
        self._content_layout.removeWidget(widget)

    def add_layout(self, layout: QLayout, stretch: int = 0) -> None:
        self._content_layout.addLayout(layout, stretch)

    def add_stretch(self, stretch: int = 1) -> None:
        self._content_layout.addStretch(stretch)

    def set_margins(self, left: int, top: int, right: int, bottom: int) -> None:
        self._content_layout.setContentsMargins(left, top, right, bottom)

    def set_max_width(self, max_width: int | None) -> None:
        """Update the maximum content width dynamically (``None`` removes constraint)."""
        self._max_width = max_width
        if max_width is None:
            self._content_widget.setMaximumWidth(16_777_215)
        else:
            self._content_widget.setMaximumWidth(max_width)

    def apply_theme(self, palette: ColorPalette) -> None:
        """Conform to ``Themeable``; transparent surface tracks ``#ContentStack``."""
        self._palette = palette
        self.style().unpolish(self)
        self.style().polish(self)
