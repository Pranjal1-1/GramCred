"""Reusable high-performance Qt model/view DataTable with pagination and theming.

Separates:
- ``ColumnDef[T]``: declarative column definition & formatting callbacks.
- ``TypedTableModel[T]``: immutable snapshot model (zero DB calls in ``data()``).
- ``SortProxyModel``: sorts using ``Qt.ItemDataRole.UserRole`` raw typed values.
- ``DataTable[T]``: ``QTableView`` + ``EmptyState`` + loading/error strip + pagination bar.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.widgets import Banner, StatusBadge
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    TYPOGRAPHY,
    ColorPalette,
)

if TYPE_CHECKING:
    from collections.abc import Callable

_INVALID_INDEX = QModelIndex()


@dataclass(frozen=True)
class ColumnDef[T]:
    """Declarative specification for one ``DataTable`` column."""

    key: str
    header: str
    display: Callable[[T], str]
    sort_value: Callable[[T], Any] | None = None
    alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft
    foreground: Callable[[T, ColorPalette], str | None] | None = None
    icon: Callable[[T, ColorPalette], QIcon | None] | None = None
    tooltip: Callable[[T], str] | None = None
    tabular_numerals: bool = False
    stretch: bool = False


class TypedTableModel[T](QAbstractTableModel):
    """Read-only Qt table model over an immutable tuple snapshot (zero I/O in ``data()``)."""

    def __init__(
        self,
        columns: list[ColumnDef[T]],
        palette: ColorPalette = LIGHT_PALETTE,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._columns: tuple[ColumnDef[T], ...] = tuple(columns)
        self._rows: tuple[T, ...] = ()
        self._palette: ColorPalette = palette
        self._tnum_font = QFont(TYPOGRAPHY.family)
        self._tnum_font.setPixelSize(TYPOGRAPHY.size_base)
        self._tnum_font.setFeature(QFont.Tag.fromString("tnum"), 1)

    def rowCount(  # noqa: N802
        self,
        parent: QModelIndex | QPersistentModelIndex = _INVALID_INDEX,
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(  # noqa: N802
        self,
        parent: QModelIndex | QPersistentModelIndex = _INVALID_INDEX,
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._columns)

    def headerData(  # noqa: N802
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        if (
            orientation == Qt.Orientation.Horizontal
            and role == int(Qt.ItemDataRole.DisplayRole)
            and 0 <= section < len(self._columns)
        ):
            return self._columns[section].header
        return None

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        if not index.isValid():
            return None
        row_idx = index.row()
        col_idx = index.column()
        if not (0 <= row_idx < len(self._rows) and 0 <= col_idx < len(self._columns)):
            return None

        row = self._rows[row_idx]
        col = self._columns[col_idx]

        if role == int(Qt.ItemDataRole.DisplayRole):
            return col.display(row)
        if role == int(Qt.ItemDataRole.UserRole):
            return col.sort_value(row) if col.sort_value is not None else col.display(row)
        if role == int(Qt.ItemDataRole.TextAlignmentRole):
            return int(col.alignment | Qt.AlignmentFlag.AlignVCenter)
        if role == int(Qt.ItemDataRole.ForegroundRole) and col.foreground is not None:
            hex_color = col.foreground(row, self._palette)
            return QColor(hex_color) if hex_color else None
        if role == int(Qt.ItemDataRole.DecorationRole) and col.icon is not None:
            return col.icon(row, self._palette)
        if role == int(Qt.ItemDataRole.ToolTipRole) and col.tooltip is not None:
            tip = col.tooltip(row)
            return tip or None
        if role == int(Qt.ItemDataRole.FontRole) and col.tabular_numerals:
            return self._tnum_font
        return None

    def set_rows(self, rows: tuple[T, ...] | list[T]) -> None:
        self.beginResetModel()
        self._rows = tuple(rows)
        self.endResetModel()

    def row_at(self, row_index: int) -> T | None:
        if 0 <= row_index < len(self._rows):
            return self._rows[row_index]
        return None

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        if self._rows and self._columns:
            top_left = self.index(0, 0)
            bottom_right = self.index(len(self._rows) - 1, len(self._columns) - 1)
            self.dataChanged.emit(
                top_left,
                bottom_right,
                [
                    int(Qt.ItemDataRole.ForegroundRole),
                    int(Qt.ItemDataRole.DecorationRole),
                ],
            )


class SortProxyModel(QSortFilterProxyModel):
    """Sorts cleanly by typed ``UserRole`` values (e.g., exact integer minor units)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSortRole(int(Qt.ItemDataRole.UserRole))
        self.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

    def lessThan(  # noqa: N802
        self,
        source_left: QModelIndex | QPersistentModelIndex,
        source_right: QModelIndex | QPersistentModelIndex,
    ) -> bool:
        left = source_left.data(int(Qt.ItemDataRole.UserRole))
        right = source_right.data(int(Qt.ItemDataRole.UserRole))
        if left is None:
            return True
        if right is None:
            return False
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            return left < right
        return str(left).lower() < str(right).lower()


class DataTable[T](QWidget):
    """Reusable model/view table widget with pagination, empty/loading/error states."""

    row_activated = Signal(object)     # emits T
    selection_changed = Signal(object) # emits T | None
    page_requested = Signal(int)       # emits target 1-based page number

    def __init__(
        self,
        columns: list[ColumnDef[T]],
        *,
        empty_icon: str = "financials",
        empty_title: str = "No records found",
        empty_message: str = "No data matches the current view.",
        paginated: bool = False,
        accessible_name: str = "Data table",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette: ColorPalette = LIGHT_PALETTE
        self._current_page = 1
        self._total_pages = 1
        self._total_count = 0
        self._paginated = paginated

        self._model = TypedTableModel(columns, palette=self._palette, parent=self)
        self._proxy = SortProxyModel(self)
        self._proxy.setSourceModel(self._model)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING.xs)

        self._status_banner = Banner("", tone="info")
        self._status_banner.hide()
        layout.addWidget(self._status_banner)

        self._empty = EmptyState(
            icon_char=empty_icon,
            title=empty_title,
            message=empty_message,
        )
        layout.addWidget(self._empty, 1)

        self._view = QTableView()
        self._view.setAccessibleName(accessible_name)
        self._view.setSortingEnabled(False)
        self._view.setModel(self._proxy)
        self._view.verticalHeader().setVisible(False)
        self._view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._view.setAlternatingRowColors(True)
        self._view.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self._view.setSortingEnabled(True)
        self._view.activated.connect(self._on_activated)
        sel = self._view.selectionModel()
        if sel is not None:
            sel.selectionChanged.connect(lambda *_: self._emit_selection())

        header = self._view.horizontalHeader()
        for idx, col in enumerate(columns):
            mode = QHeaderView.ResizeMode.Stretch if col.stretch else QHeaderView.ResizeMode.ResizeToContents
            header.setSectionResizeMode(idx, mode)
        layout.addWidget(self._view, 1)

        # Pagination bar
        self._pager = QWidget()
        pager_row = QHBoxLayout(self._pager)
        pager_row.setContentsMargins(0, SPACING.xs, 0, 0)
        pager_row.setSpacing(SPACING.sm)

        self._range_label = QLabel("")
        self._range_label.setObjectName("MutedLabel")
        pager_row.addWidget(self._range_label)

        self._filtered_badge = StatusBadge("Filtered", tone="info")
        self._filtered_badge.hide()
        pager_row.addWidget(self._filtered_badge)

        pager_row.addStretch()

        self._prev_btn = QPushButton("Previous")
        self._prev_btn.setObjectName("SecondaryButton")
        self._prev_btn.setAccessibleName("Previous page")
        self._prev_btn.clicked.connect(lambda: self.page_requested.emit(max(1, self._current_page - 1)))
        pager_row.addWidget(self._prev_btn)

        self._page_label = QLabel("Page 1 of 1")
        self._page_label.setObjectName("SecondaryLabel")
        pager_row.addWidget(self._page_label)

        self._next_btn = QPushButton("Next")
        self._next_btn.setObjectName("SecondaryButton")
        self._next_btn.setAccessibleName("Next page")
        self._next_btn.clicked.connect(
            lambda: self.page_requested.emit(min(self._total_pages, self._current_page + 1))
        )
        pager_row.addWidget(self._next_btn)

        self._pager.setVisible(paginated)
        layout.addWidget(self._pager)
        self._view.hide()

    @property
    def view(self) -> QTableView:
        return self._view

    @property
    def model(self) -> TypedTableModel[T]:
        return self._model

    def rowCount(self) -> int:  # noqa: N802
        """Convenience row count matching legacy QTableWidget test assertions."""
        return self._proxy.rowCount()

    def set_rows(
        self,
        rows: tuple[T, ...] | list[T],
        *,
        total_count: int | None = None,
        page: int = 1,
        page_size: int = 250,
        is_filtered: bool = False,
    ) -> None:
        self._status_banner.hide()
        self._model.set_rows(rows)
        has_rows = len(rows) > 0
        self._view.setVisible(has_rows)
        self._empty.setVisible(not has_rows)

        if self._paginated:
            total = total_count if total_count is not None else len(rows)
            self._total_count = max(0, total)
            self._total_pages = 1 if self._total_count <= 0 else (self._total_count + page_size - 1) // page_size
            self._current_page = max(1, min(page, self._total_pages))
            if has_rows:
                start = (self._current_page - 1) * page_size + 1
                end = start + len(rows) - 1
                self._range_label.setText(f"Showing {start:,}-{end:,} of {self._total_count:,}")
            else:
                self._range_label.setText("0 entries")
            self._filtered_badge.setVisible(is_filtered)
            self._page_label.setText(f"Page {self._current_page} of {self._total_pages}")
            self._prev_btn.setEnabled(self._current_page > 1)
            self._next_btn.setEnabled(self._current_page < self._total_pages)
            self._pager.setVisible(self._total_count > 0 or is_filtered)

    def set_loading(self, message: str = "Loading records...") -> None:
        self._status_banner.set_tone("info", message)
        self._status_banner.show()

    def set_error(self, message: str) -> None:
        self._status_banner.set_tone("danger", message)
        self._status_banner.show()

    def selected_row(self) -> T | None:
        sel = self._view.selectionModel()
        if sel is None:
            return None
        indexes = sel.selectedRows()
        if not indexes:
            return None
        src = self._proxy.mapToSource(indexes[0])
        return self._model.row_at(src.row())

    def row_at_view(self, view_row: int) -> T | None:
        """Return the domain row displayed at ``view_row`` after proxy sorting."""
        if view_row < 0 or view_row >= self._proxy.rowCount():
            return None
        src = self._proxy.mapToSource(self._proxy.index(view_row, 0))
        return self._model.row_at(src.row())

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._model.apply_theme(palette)
        self._empty.apply_theme(palette)
        self._status_banner.apply_theme(palette)
        self._filtered_badge.apply_theme(palette)

    def _on_activated(self, proxy_index: QModelIndex) -> None:
        src = self._proxy.mapToSource(proxy_index)
        row = self._model.row_at(src.row())
        if row is not None:
            self.row_activated.emit(row)

    def _emit_selection(self) -> None:
        self.selection_changed.emit(self.selected_row())
