"""Native Qt date-range picker with presets, calendar popups, and validation.

Uses ``QComboBox``, ``QDateEdit`` (``calendarPopup=True``), and ``QPushButton``
to stay 100% native to Windows/PySide6. Emits ISO ``YYYY-MM-DD`` bounds (or
``None`` for unbounded ends) compatible with GramCred's service contracts.
"""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)

DEFAULT_PRESETS: tuple[tuple[str, str], ...] = (
    ("All Time", "all"),
    ("Last 30 Days", "30"),
    ("Last 90 Days", "90"),
    ("Last 6 Months", "180"),
    ("This Year", "ytd"),
    ("Custom Range", "custom"),
)


def preset_bounds(preset_key: str, *, today: date | None = None) -> tuple[date | None, date | None]:
    """Compute inclusive ISO date bounds for a preset key."""
    ref = today or date.today()
    if preset_key == "30":
        return (ref - timedelta(days=30), ref)
    if preset_key == "90":
        return (ref - timedelta(days=90), ref)
    if preset_key == "180":
        return (ref - timedelta(days=180), ref)
    if preset_key == "ytd":
        return (date(ref.year, 1, 1), ref)
    return (None, None)


def _to_qdate(value: date) -> QDate:
    return QDate(value.year, value.month, value.day)


class DateRangePicker(QWidget):
    """Reusable preset + native ``QDateEdit`` range filter with validation."""

    range_changed = Signal(object, object)  # (from_iso: str | None, to_iso: str | None)

    def __init__(
        self,
        *,
        presets: tuple[tuple[str, str], ...] = DEFAULT_PRESETS,
        show_custom_fields: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("DateRangePicker")
        self.setAccessibleName("Date range filter")
        self._palette: ColorPalette = LIGHT_PALETTE
        self._from_iso: str | None = None
        self._to_iso: str | None = None
        self._valid = True
        self._show_custom_fields = show_custom_fields

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(SPACING.xxs)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING.sm)

        self._preset_combo = QComboBox()
        self._preset_combo.setMinimumWidth(136)
        self._preset_combo.setAccessibleName("Date range preset")
        self._preset_combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for label, key in presets:
            self._preset_combo.addItem(label, key)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        row.addWidget(self._preset_combo)

        today = date.today()
        self._start_edit = QDateEdit(_to_qdate(today - timedelta(days=30)))
        self._start_edit.setCalendarPopup(True)
        self._start_edit.setDisplayFormat("yyyy-MM-dd")
        self._start_edit.setMinimumWidth(146)
        self._start_edit.setAccessibleName("Start date")
        self._start_edit.setAccessibleDescription("Inclusive start date in YYYY-MM-DD format")
        self._start_edit.setToolTip("Start date (YYYY-MM-DD)")
        self._start_edit.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._start_edit.dateChanged.connect(self._on_custom_date_changed)

        self._sep_label = QLabel("\u2013")
        self._sep_label.setObjectName("MutedLabel")

        self._end_edit = QDateEdit(_to_qdate(today))
        self._end_edit.setCalendarPopup(True)
        self._end_edit.setDisplayFormat("yyyy-MM-dd")
        self._end_edit.setMinimumWidth(146)
        self._end_edit.setAccessibleName("End date")
        self._end_edit.setAccessibleDescription("Inclusive end date in YYYY-MM-DD format")
        self._end_edit.setToolTip("End date (YYYY-MM-DD)")
        self._end_edit.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._end_edit.dateChanged.connect(self._on_custom_date_changed)

        row.addWidget(self._start_edit)
        row.addWidget(self._sep_label)
        row.addWidget(self._end_edit)

        self._reset_btn = QPushButton("Reset")
        self._reset_btn.setObjectName("GhostButton")
        self._reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reset_btn.setAccessibleName("Reset date range")
        self._reset_btn.setToolTip("Reset filter to All Time")
        self._reset_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._reset_btn.clicked.connect(self.reset)
        row.addWidget(self._reset_btn)

        root.addLayout(row)

        self._error_label = QLabel("")
        self._error_label.setObjectName("DateRangeError")
        self._error_label.setAccessibleName("Date range validation error")
        self._error_label.setWordWrap(True)
        self._error_label.hide()
        root.addWidget(self._error_label)

        QWidget.setTabOrder(self._preset_combo, self._start_edit)
        QWidget.setTabOrder(self._start_edit, self._end_edit)
        QWidget.setTabOrder(self._end_edit, self._reset_btn)

        self._sync_custom_visibility()

    @property
    def preset_key(self) -> str:
        return str(self._preset_combo.currentData() or "all")

    @property
    def from_date(self) -> str | None:
        return self._from_iso

    @property
    def to_date(self) -> str | None:
        return self._to_iso

    @property
    def is_valid(self) -> bool:
        return self._valid

    @property
    def validation_error(self) -> str:
        return self._error_label.text()

    def set_preset(self, preset_key: str) -> None:
        """Select a preset programmatically and emit ``range_changed``."""
        idx = self._preset_combo.findData(preset_key)
        if idx < 0:
            raise ValueError(f"Unknown date range preset: {preset_key!r}")
        if idx == self._preset_combo.currentIndex():
            self._on_preset_changed(idx)
        else:
            self._preset_combo.setCurrentIndex(idx)

    def set_range(self, from_iso: str | None, to_iso: str | None) -> bool:
        """Set explicit ISO date bounds; returns ``False`` and blocks emit if invalid."""
        if from_iso is None and to_iso is None:
            self.reset()
            return True
        parsed_start = QDate.fromString(from_iso, Qt.DateFormat.ISODate) if from_iso else None
        parsed_end = QDate.fromString(to_iso, Qt.DateFormat.ISODate) if to_iso else None
        if (parsed_start is not None and not parsed_start.isValid()) or (
            parsed_end is not None and not parsed_end.isValid()
        ):
            self._set_invalid("Dates must use valid YYYY-MM-DD format.")
            return False

        self._preset_combo.blockSignals(True)
        custom_idx = self._preset_combo.findData("custom")
        if custom_idx >= 0:
            self._preset_combo.setCurrentIndex(custom_idx)
        self._preset_combo.blockSignals(False)
        self._sync_custom_visibility()

        self._start_edit.blockSignals(True)
        self._end_edit.blockSignals(True)
        if parsed_start is not None:
            self._start_edit.setDate(parsed_start)
        if parsed_end is not None:
            self._end_edit.setDate(parsed_end)
        self._start_edit.blockSignals(False)
        self._end_edit.blockSignals(False)

        return self._validate_and_emit(
            self._start_edit.date() if parsed_start is not None else None,
            self._end_edit.date() if parsed_end is not None else None,
        )

    def reset(self) -> None:
        """Reset back to ``All Time`` and clear validation errors."""
        self._clear_invalid()
        all_idx = self._preset_combo.findData("all")
        if all_idx >= 0 and self._preset_combo.currentIndex() != all_idx:
            self._preset_combo.setCurrentIndex(all_idx)
            return
        changed = self._from_iso is not None or self._to_iso is not None
        self._from_iso = None
        self._to_iso = None
        self._sync_custom_visibility()
        if changed:
            self.range_changed.emit(None, None)

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self.style().unpolish(self)
        self.style().polish(self)

    def _on_preset_changed(self, _index: int) -> None:
        key = self.preset_key
        self._sync_custom_visibility()
        if key == "custom":
            self._validate_and_emit(self._start_edit.date(), self._end_edit.date())
            return
        self._clear_invalid()
        start_dt, end_dt = preset_bounds(key)
        if start_dt is not None and end_dt is not None:
            self._start_edit.blockSignals(True)
            self._end_edit.blockSignals(True)
            self._start_edit.setDate(_to_qdate(start_dt))
            self._end_edit.setDate(_to_qdate(end_dt))
            self._start_edit.blockSignals(False)
            self._end_edit.blockSignals(False)
        self._from_iso = start_dt.isoformat() if start_dt is not None else None
        self._to_iso = end_dt.isoformat() if end_dt is not None else None
        self.range_changed.emit(self._from_iso, self._to_iso)

    def _on_custom_date_changed(self) -> None:
        if self.preset_key != "custom":
            self._preset_combo.blockSignals(True)
            custom_idx = self._preset_combo.findData("custom")
            if custom_idx >= 0:
                self._preset_combo.setCurrentIndex(custom_idx)
            self._preset_combo.blockSignals(False)
        self._validate_and_emit(self._start_edit.date(), self._end_edit.date())

    def _validate_and_emit(self, start_q: QDate | None, end_q: QDate | None) -> bool:
        if start_q is not None and end_q is not None and start_q > end_q:
            self._set_invalid("Start date must be on or before end date.")
            return False
        self._clear_invalid()
        self._from_iso = start_q.toString(Qt.DateFormat.ISODate) if start_q is not None else None
        self._to_iso = end_q.toString(Qt.DateFormat.ISODate) if end_q is not None else None
        self.range_changed.emit(self._from_iso, self._to_iso)
        return True

    def _set_invalid(self, message: str) -> None:
        self._valid = False
        self._error_label.setText(message)
        self._error_label.show()

    def _clear_invalid(self) -> None:
        self._valid = True
        self._error_label.setText("")
        self._error_label.hide()

    def _sync_custom_visibility(self) -> None:
        is_custom = self.preset_key == "custom"
        show_dates = self._show_custom_fields and is_custom
        self._start_edit.setVisible(show_dates)
        self._sep_label.setVisible(show_dates)
        self._end_edit.setVisible(show_dates)
        self._reset_btn.setVisible(self.preset_key != "all" or not self._valid)


__all__ = ["DEFAULT_PRESETS", "DateRangePicker", "preset_bounds"]
