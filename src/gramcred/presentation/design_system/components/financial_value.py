"""Reusable tabular-numeral financial value display widget.

Formats exact integer minor-unit amounts (never binary floats) using GramCred's
shared currency formatters, semantic design tokens, and accessible labels.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLabel, QWidget

from gramcred.presentation.design_system.formatters import (
    format_compact_currency,
    format_currency,
)
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    TYPOGRAPHY,
    ColorPalette,
)


def _validate_minor_units(amount_minor: int | None) -> int | None:
    if amount_minor is None:
        return None
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        raise TypeError(
            "FinancialValue requires an exact int minor-unit amount or None, "
            f"got {type(amount_minor).__name__}"
        )
    return amount_minor


class FinancialValue(QLabel):
    """Exact minor-unit currency label with tabular numerals and WCAG metadata."""

    def __init__(
        self,
        amount_minor: int | None = None,
        currency: str = "INR",
        *,
        signed: bool = False,
        compact: bool = False,
        semantic: bool = False,
        unavailable_text: str = "\u2014",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("FinancialValue")
        self._palette: ColorPalette = LIGHT_PALETTE
        self._amount_minor: int | None = None
        self._currency = currency.strip().upper() or "INR"
        self._signed = signed
        self._compact = compact
        self._semantic = semantic
        self._unavailable_text = unavailable_text
        self._tone = "primary"

        # Enable verified Qt 6.11 tabular numerals so digits align vertically.
        tnum_font = QFont(TYPOGRAPHY.family)
        tnum_font.setFeature(QFont.Tag.fromString("tnum"), 1)
        self.setFont(tnum_font)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.set_value(amount_minor)

    @property
    def amount_minor(self) -> int | None:
        return self._amount_minor

    @property
    def currency(self) -> str:
        return self._currency

    @property
    def tone(self) -> str:
        return self._tone

    def set_value(
        self,
        amount_minor: int | None,
        *,
        currency: str | None = None,
        signed: bool | None = None,
        compact: bool | None = None,
        semantic: bool | None = None,
        unavailable_text: str | None = None,
    ) -> None:
        """Update displayed monetary value using exact integer minor units."""
        self._amount_minor = _validate_minor_units(amount_minor)
        if currency is not None:
            self._currency = currency.strip().upper() or "INR"
        if signed is not None:
            self._signed = signed
        if compact is not None:
            self._compact = compact
        if semantic is not None:
            self._semantic = semantic
        if unavailable_text is not None:
            self._unavailable_text = unavailable_text
        self._refresh()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Update semantic ink color for the active Light/Dark palette."""
        self._palette = palette
        self._apply_tone_style()

    def _refresh(self) -> None:
        if self._amount_minor is None:
            self.setText(self._unavailable_text)
            self.setToolTip(f"Unavailable ({self._unavailable_text})")
            self.setAccessibleName(f"Financial value: {self._unavailable_text}")
            self.setAccessibleDescription("Financial figure is unavailable or restricted.")
            self._tone = "muted"
            self._apply_tone_style()
            return

        full_text = format_currency(self._amount_minor, self._currency, signed=self._signed)
        display_text = (
            format_compact_currency(self._amount_minor, self._currency)
            if self._compact
            else full_text
        )
        if self._compact and self._signed and self._amount_minor > 0:
            display_text = f"+{display_text}"

        self.setText(display_text)
        self.setToolTip(full_text)

        if self._amount_minor > 0:
            polarity = "Positive"
            self._tone = "success" if (self._semantic or self._signed) else "primary"
        elif self._amount_minor < 0:
            polarity = "Negative"
            self._tone = "danger" if self._semantic else "primary"
        else:
            polarity = "Zero"
            self._tone = "neutral" if self._semantic else "primary"

        a11y_text = f"{polarity} {full_text.lstrip('+-')}"
        self.setAccessibleName(a11y_text)
        self.setAccessibleDescription(f"Exact monetary amount: {full_text}")
        self._apply_tone_style()

    def _apply_tone_style(self) -> None:
        if self.property("tone") != self._tone:
            self.setProperty("tone", self._tone)
            self.style().unpolish(self)
            self.style().polish(self)


__all__ = ["FinancialValue"]
