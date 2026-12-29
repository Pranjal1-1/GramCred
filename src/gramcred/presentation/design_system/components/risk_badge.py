"""Accessible icon-and-text risk severity badge (WCAG 1.4.1 / grayscale-safe).

Maps directly to GramCred's existing ``RiskLevel`` domain enum (``low``,
``medium``, ``high``) plus neutral ``unassessed`` / ``unavailable`` states.
Never invents severity categories or modifies risk thresholds.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QWidget

from gramcred.domain.entities.risk import RiskLevel
from gramcred.presentation.design_system.icons import render_icon_pixmap
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)

# (display_label, icon_name, object_name, accessible_prefix)
_RISK_SPECS: dict[str, tuple[str, str, str, str]] = {
    RiskLevel.LOW.value: ("Low", "shield_check", "RiskBadgeLow", "Low risk"),
    RiskLevel.MEDIUM.value: ("Medium", "alert", "RiskBadgeMedium", "Medium risk"),
    RiskLevel.HIGH.value: ("High", "risk", "RiskBadgeHigh", "High risk"),
    "unassessed": ("Unassessed", "info", "RiskBadgeNeutral", "Unassessed risk"),
    "unavailable": ("Unavailable", "info", "RiskBadgeNeutral", "Risk status unavailable"),
}


def normalize_risk_key(level: RiskLevel | str | None) -> str:
    """Validate and normalize a ``RiskLevel`` or neutral key explicitly."""
    if level is None:
        return "unassessed"
    if isinstance(level, RiskLevel):
        return level.value
    cleaned = str(level).strip().lower()
    if not cleaned:
        return "unassessed"
    if cleaned not in _RISK_SPECS:
        valid = ", ".join(sorted(_RISK_SPECS))
        raise ValueError(f"Unsupported risk severity {level!r}; expected one of: {valid}")
    return cleaned


class RiskBadge(QFrame):
    """Compact icon + text risk severity pill distinguishable in grayscale."""

    def __init__(
        self,
        level: RiskLevel | str | None = None,
        *,
        score: int | None = None,
        show_suffix: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(26)
        self._palette: ColorPalette = LIGHT_PALETTE
        self._level_key = "unassessed"
        self._score: int | None = None
        self._show_suffix = show_suffix

        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACING.sm, 2, SPACING.sm, 2)
        layout.setSpacing(SPACING.xs)

        self._icon = QLabel()
        self._icon.setFixedSize(14, 14)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._icon)

        self._label = QLabel()
        self._label.setObjectName("RiskBadgeText")
        layout.addWidget(self._label)

        self.set_level(level, score=score)

    @property
    def level_key(self) -> str:
        return self._level_key

    @property
    def icon_name(self) -> str:
        return _RISK_SPECS[self._level_key][1]

    @property
    def text(self) -> str:
        return self._label.text()

    def set_level(
        self,
        level: RiskLevel | str | None,
        *,
        score: int | None = None,
        show_suffix: bool | None = None,
    ) -> None:
        """Update severity state using validated domain keys."""
        self._level_key = normalize_risk_key(level)
        if score is not None:
            self._score = max(0, min(100, int(score)))
        elif level is None or self._level_key in {"unassessed", "unavailable"}:
            self._score = None
        else:
            self._score = None
        if show_suffix is not None:
            self._show_suffix = show_suffix
        self._refresh()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Re-render icon color and QSS pill against active palette."""
        self._palette = palette
        self._refresh()

    def _color_hex(self) -> str:
        p = self._palette
        if self._level_key == RiskLevel.LOW.value:
            return p.risk_low.hex()
        if self._level_key == RiskLevel.MEDIUM.value:
            return p.risk_medium.hex()
        if self._level_key == RiskLevel.HIGH.value:
            return p.risk_high.hex()
        return p.text_secondary.hex()

    def _refresh(self) -> None:
        label_base, icon_name, obj_name, a11y_prefix = _RISK_SPECS[self._level_key]
        display = f"{label_base} Risk" if self._show_suffix and self._level_key in {
            RiskLevel.LOW.value,
            RiskLevel.MEDIUM.value,
            RiskLevel.HIGH.value,
        } else label_base
        if self._score is not None:
            display = f"{display} \u00b7 {self._score}"
            a11y_desc = f"{a11y_prefix}, score {self._score} out of 100"
        else:
            a11y_desc = a11y_prefix

        self.setObjectName(obj_name)
        self._label.setText(display)
        self._icon.setPixmap(render_icon_pixmap(icon_name, self._color_hex(), size=13))
        self.setAccessibleName(a11y_desc)
        self.setAccessibleDescription(
            f"Risk classification indicator: {a11y_desc}. "
            f"Icon shape: {icon_name.replace('_', ' ')}."
        )
        self.setToolTip(a11y_desc)
        self.style().unpolish(self)
        self.style().polish(self)
        self._label.style().unpolish(self._label)
        self._label.style().polish(self._label)


__all__ = ["RiskBadge", "normalize_risk_key"]
