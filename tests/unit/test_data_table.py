"""Unit & UI tests for B5 reusable DataTable, model/view sorting, paging, and theming."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import Qt

from gramcred.presentation.design_system.components.data_table import ColumnDef, DataTable
from gramcred.presentation.design_system.formatters import format_currency
from gramcred.presentation.design_system.tokens import DARK_PALETTE, LIGHT_PALETTE

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot


@dataclass(frozen=True)
class _SampleRow:
    label: str
    amount_minor: int
    date_iso: str


def _columns() -> list[ColumnDef[_SampleRow]]:
    return [
        ColumnDef(key="date", header="Date", display=lambda r: r.date_iso, sort_value=lambda r: r.date_iso),
        ColumnDef(key="label", header="Label", display=lambda r: r.label, stretch=True),
        ColumnDef(
            key="amount",
            header="Amount",
            display=lambda r: format_currency(r.amount_minor, "INR"),
            sort_value=lambda r: r.amount_minor,
            alignment=Qt.AlignmentFlag.AlignRight,
            foreground=lambda r, p: p.success.hex() if r.amount_minor >= 0 else p.danger.hex(),
            tabular_numerals=True,
        ),
    ]


@pytest.mark.ui
class TestDataTable:
    """Verify model/view counts, typed sorting, empty/error states, pagination, and themes."""

    def test_empty_loading_error_and_populated_states(self, qtbot: QtBot) -> None:
        table = DataTable(_columns(), paginated=True, accessible_name="Ledger")
        qtbot.addWidget(table)
        assert table.rowCount() == 0
        assert not table.view.isVisibleTo(table)

        table.set_loading("Loading...")
        assert table._status_banner.isVisibleTo(table)

        table.set_error("Read failed")
        assert table._status_banner.isVisibleTo(table)

        rows = [
            _SampleRow("Small", 5000, "2026-12-01"),
            _SampleRow("Large", 120000, "2026-12-02"),
            _SampleRow("Negative", -3000, "2026-12-03"),
        ]
        table.set_rows(rows, total_count=530, page=1, page_size=250, is_filtered=True)
        assert table.rowCount() == 3
        assert table.view.isVisibleTo(table)
        assert not table._status_banner.isVisibleTo(table)
        assert table._filtered_badge.isVisibleTo(table)
        assert "Showing 1-3 of 530" in table._range_label.text()
        assert "Page 1 of 3" in table._page_label.text()
        assert not table._prev_btn.isEnabled()
        assert table._next_btn.isEnabled()

        # Page navigation signal
        with qtbot.waitSignal(table.page_requested, timeout=1000) as sig:
            table._next_btn.click()
        assert sig.args == [2]

    def test_numeric_sort_uses_user_role_not_string(self, qtbot: QtBot) -> None:
        table = DataTable(_columns())
        qtbot.addWidget(table)
        rows = [
            _SampleRow("Hundred", 10000, "2026-12-01"),
            _SampleRow("Twenty", 2000, "2026-12-02"),
            _SampleRow("Thousand", 100000, "2026-12-03"),
        ]
        table.set_rows(rows)

        table.view.sortByColumn(2, Qt.SortOrder.AscendingOrder)
        assert table._proxy.index(0, 1).data() == "Twenty"
        assert table._proxy.index(1, 1).data() == "Hundred"
        assert table._proxy.index(2, 1).data() == "Thousand"

        # Selection & theme update
        table.view.selectRow(0)
        selected = table.selected_row()
        assert selected is not None and selected.label == "Twenty"

        table.apply_theme(DARK_PALETTE)
        assert table._proxy.index(0, 2).data(int(Qt.ItemDataRole.ForegroundRole)).name() == DARK_PALETTE.success.hex()
        table.apply_theme(LIGHT_PALETTE)
        assert table._proxy.index(0, 2).data(int(Qt.ItemDataRole.ForegroundRole)).name() == LIGHT_PALETTE.success.hex()

    def test_large_dataset_snapshot_resets_cleanly(self, qtbot: QtBot) -> None:
        table = DataTable(_columns(), paginated=True)
        qtbot.addWidget(table)
        rows = [_SampleRow(f"Row {i}", i * 100, "2026-12-01") for i in range(500)]
        table.set_rows(rows, total_count=5000, page=1, page_size=500)
        assert table.rowCount() == 500
        assert table.model.columnCount() == 3
        assert "Showing 1-500 of 5,000" in table._range_label.text()
