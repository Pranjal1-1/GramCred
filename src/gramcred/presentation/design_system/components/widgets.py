"""Reusable Calm Precision Fintech UI components.

Centralized cards, badges, banners, risk gauge, filter bar, and
non-blocking toast notifications shared across all GramCred pages.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gramcred.presentation.design_system.components.financial_value import FinancialValue
from gramcred.presentation.design_system.components.risk_badge import RiskBadge
from gramcred.presentation.design_system.icons import render_icon_pixmap, svg_icon
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    TYPOGRAPHY,
    ColorPalette,
)

if TYPE_CHECKING:
    from collections.abc import Callable


_BADGE_OBJECT_NAMES: dict[str, str] = {
    "success": "BadgeSuccess",
    "warning": "BadgeWarning",
    "danger": "BadgeDanger",
    "info": "BadgeInfo",
    "neutral": "BadgeNeutral",
}


class StatusBadge(QLabel):
    """Compact semantic pill badge (success, warning, danger, info, neutral)."""

    def __init__(
        self,
        text: str,
        tone: str = "neutral",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(26)
        self.set_tone(tone)

    def set_tone(self, tone: str, text: str | None = None) -> None:
        self.setObjectName(_BADGE_OBJECT_NAMES.get(tone, "BadgeNeutral"))
        if text is not None:
            self.setText(text)
        self.style().unpolish(self)
        self.style().polish(self)

    def apply_theme(self, palette: ColorPalette) -> None:
        """Re-polish badge against active QSS palette (conforms to Themeable)."""
        del palette
        self.style().unpolish(self)
        self.style().polish(self)


class SectionCard(QFrame):
    """Structured content card with optional title, subtitle, and header action."""

    def __init__(
        self,
        title: str = "",
        subtitle: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("SectionCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(SPACING.base, SPACING.base, SPACING.base, SPACING.base)
        self._root.setSpacing(SPACING.md)

        self._header_row: QHBoxLayout | None = None
        if title or subtitle:
            self._header_row = QHBoxLayout()
            self._header_row.setSpacing(SPACING.sm)
            text_col = QVBoxLayout()
            text_col.setSpacing(SPACING.xxs)
            if title:
                t_lbl = QLabel(title)
                t_lbl.setObjectName("SectionTitle")
                text_col.addWidget(t_lbl)
            if subtitle:
                s_lbl = QLabel(subtitle)
                s_lbl.setObjectName("MutedLabel")
                s_lbl.setStyleSheet(f"font-size: {TYPOGRAPHY.size_xs}px;")
                text_col.addWidget(s_lbl)
            self._header_row.addLayout(text_col, 1)
            self._root.addLayout(self._header_row)

        self.body_layout = QVBoxLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(SPACING.sm)
        self._root.addLayout(self.body_layout, 1)

    def add_header_widget(self, widget: QWidget) -> None:
        if self._header_row is not None:
            self._header_row.addWidget(widget)


class KpiCard(QFrame):
    """Token-styled KPI metric card with tabular numerals, icon, hint, and a11y metadata."""

    def __init__(
        self,
        label: str,
        value: str = "-",
        *,
        hint: str = "",
        icon_name: str = "",
        accent_tone: str = "primary",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("MetricCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._metric_label_text = label
        self._icon_name = icon_name
        self._accent_tone = accent_tone
        self._loading = False
        self._semantic_value_tone: str | None = None
        self._palette: ColorPalette = LIGHT_PALETTE

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.base, SPACING.md, SPACING.base, SPACING.md)
        layout.setSpacing(SPACING.xs)

        top = QHBoxLayout()
        top.setSpacing(SPACING.sm)
        self._label = QLabel(label.upper())
        self._label.setObjectName("MetricLabel")
        self._label.setWordWrap(True)
        top.addWidget(self._label, 1)

        self._icon_label = QLabel()
        self._icon_label.setFixedSize(28, 28)
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if not icon_name:
            self._icon_label.hide()
        top.addWidget(self._icon_label)
        layout.addLayout(top)

        self._value = FinancialValue(None, unavailable_text=value)
        self._value.setObjectName("MetricValue")
        self._value.setText(value)
        val_font = self._value.font()
        val_font.setPixelSize(TYPOGRAPHY.size_xl)
        val_font.setWeight(val_font.Weight.Bold)
        self._value.setFont(val_font)
        self._value.setWordWrap(False)
        layout.addWidget(self._value)

        self._hint = QLabel(hint)
        self._hint.setObjectName("MetricDelta")
        self._hint.setWordWrap(True)
        self._hint.setVisible(bool(hint))
        layout.addWidget(self._hint)

        self._update_accessibility(value, hint)
        self.apply_theme(self._palette)

    def set_value(self, value: str, *, hint: str | None = None) -> None:
        """Set formatted text metric value (backward-compatible API)."""
        self._loading = False
        self._semantic_value_tone = None
        self._value.setText(value)
        self._value.setToolTip(value)
        if hint is not None:
            self._hint.setText(hint)
            self._hint.setVisible(bool(hint))
        self._update_accessibility(value, self._hint.text() if self._hint.isVisible() else "")
        self.apply_theme(self._palette)

    def set_financial_value(
        self,
        amount_minor: int | None,
        currency: str = "INR",
        *,
        signed: bool = False,
        compact: bool = False,
        semantic: bool = False,
        hint: str | None = None,
        unavailable_text: str = "\u2014",
    ) -> None:
        """Populate card value directly from exact integer minor units."""
        self._loading = False
        self._value.set_value(
            amount_minor,
            currency=currency,
            signed=signed,
            compact=compact,
            semantic=semantic,
            unavailable_text=unavailable_text,
        )
        self._semantic_value_tone = self._value.tone if (semantic or signed or amount_minor is None) else None
        if hint is not None:
            self._hint.setText(hint)
            self._hint.setVisible(bool(hint))
        self._update_accessibility(
            self._value.accessibleName(),
            self._hint.text() if self._hint.isVisible() else "",
        )
        self.apply_theme(self._palette)

    def set_loading(self, loading: bool, label: str = "Loading\u2026") -> None:
        """Display restrained non-blocking loading text without altering layout height."""
        self._loading = loading
        if loading:
            self._semantic_value_tone = "muted"
            self._value.setText(label)
            self._value.setToolTip(label)
            self._update_accessibility(label, "")
            self.apply_theme(self._palette)

    def set_tone(self, tone: str) -> None:
        self._accent_tone = tone
        self.apply_theme(self._palette)

    def _update_accessibility(self, value_text: str, hint_text: str) -> None:
        self.setAccessibleName(f"{self._metric_label_text}: {value_text}")
        self.setAccessibleDescription(
            f"{self._metric_label_text} is {value_text}."
            + (f" {hint_text}" if hint_text else "")
        )

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        fg_map = {
            "primary": (palette.primary, palette.primary_subtle),
            "success": (palette.success, palette.success_subtle),
            "warning": (palette.warning, palette.warning_subtle),
            "danger": (palette.danger, palette.danger_subtle),
            "info": (palette.info, palette.info_subtle),
        }
        fg, bg = fg_map.get(self._accent_tone, (palette.primary, palette.primary_subtle))
        if self._icon_name:
            self._icon_label.setPixmap(
                render_icon_pixmap(self._icon_name, fg.hex(), size=15)
            )
            self._icon_label.setStyleSheet(
                f"background-color: {bg.hex()}; border-radius: 6px;"
            )
        value_color_map = {
            "success": palette.success.hex(),
            "danger": palette.danger.hex(),
            "muted": palette.text_tertiary.hex(),
            "neutral": palette.text_secondary.hex(),
        }
        val_hex = value_color_map.get(self._semantic_value_tone or "", palette.text_primary.hex())
        self._value.setStyleSheet(f"color: {val_hex}; background: transparent;")


class RiskGaugeBar(QWidget):
    """Restrained linear risk score indicator (0..100) paired with icon+text ``RiskBadge``."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._score = 0
        self._level = "unassessed"
        self._unavailable = True
        self._palette: ColorPalette = LIGHT_PALETTE

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING.xs)

        row = QHBoxLayout()
        row.setSpacing(SPACING.sm)
        self._title = QLabel("Risk Score")
        self._title.setObjectName("SecondaryLabel")
        row.addWidget(self._title)
        row.addStretch()

        self._badge = RiskBadge(None)
        row.addWidget(self._badge)

        self._value = QLabel("\u2014 / 100")
        self._value.setObjectName("SectionTitle")
        row.addWidget(self._value)
        layout.addLayout(row)

        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(10)
        layout.addWidget(self._bar)

        self.setAccessibleName("Risk score unassessed")
        self.apply_theme(self._palette)

    @property
    def badge(self) -> RiskBadge:
        return self._badge

    def set_score(self, score: int, level: str = "low") -> None:
        self._unavailable = False
        self._score = max(0, min(100, int(score)))
        self._level = level.strip().lower() or "low"
        self._bar.setValue(self._score)
        self._value.setText(f"{self._score} / 100")
        self._badge.set_level(self._level, show_suffix=False)
        a11y = f"Risk score {self._score} out of 100, {self._badge.text} risk"
        self.setAccessibleName(a11y)
        self.setAccessibleDescription(a11y)
        self._bar.setAccessibleName(a11y)
        self.apply_theme(self._palette)

    def set_unavailable(self, text: str = "unassessed") -> None:
        """Render an honest unassessed/unavailable indicator with zero misleading fill."""
        self._unavailable = True
        self._score = 0
        self._level = text.strip().lower() if text.strip().lower() in {"unassessed", "unavailable"} else "unassessed"
        self._bar.setValue(0)
        self._value.setText("\u2014 / 100")
        self._badge.set_level(self._level)
        a11y = f"Risk score {self._badge.text.lower()}"
        self.setAccessibleName(a11y)
        self.setAccessibleDescription(a11y)
        self._bar.setAccessibleName(a11y)
        self.apply_theme(self._palette)

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._badge.apply_theme(palette)
        color = {
            "high": palette.risk_high,
            "medium": palette.risk_medium,
            "low": palette.risk_low,
        }.get(self._level, palette.border)
        self._bar.setStyleSheet(
            f"QProgressBar {{ background-color: {palette.surface_sunken.hex()}; "
            f"border-radius: 5px; }}"
            f"QProgressBar::chunk {{ background-color: {color.hex()}; border-radius: 5px; }}"
        )


class Banner(QFrame):
    """Inline semantic info / warning / success / danger callout banner."""

    def __init__(
        self,
        text: str = "",
        *,
        tone: str = "info",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._tone = tone
        self._palette: ColorPalette = LIGHT_PALETTE

        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        layout.setSpacing(SPACING.sm)

        self._icon = QLabel()
        self._icon.setFixedSize(18, 18)
        layout.addWidget(self._icon)

        self._label = QLabel(text)
        self._label.setWordWrap(True)
        layout.addWidget(self._label, 1)

        self.set_tone(tone)

    def set_text(self, text: str) -> None:
        self._label.setText(text)

    def set_tone(self, tone: str, text: str | None = None) -> None:
        self._tone = tone
        obj = {
            "success": "BannerSuccess",
            "warning": "BannerWarning",
            "danger": "BannerDanger",
        }.get(tone, "BannerInfo")
        self.setObjectName(obj)
        if text is not None:
            self._label.setText(text)
        self.style().unpolish(self)
        self.style().polish(self)
        self.apply_theme(self._palette)

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        icon_map = {
            "success": ("check", palette.success.hex()),
            "warning": ("alert", palette.warning.hex()),
            "danger": ("alert", palette.danger.hex()),
        }
        icon_name, color = icon_map.get(self._tone, ("info", palette.info.hex()))
        self._icon.setPixmap(render_icon_pixmap(icon_name, color, size=16))


class ToastNotification(QFrame):
    """Non-blocking bottom-right toast notification."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("ToastFrame")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._palette: ColorPalette = LIGHT_PALETTE
        self._tone = "info"

        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACING.md, SPACING.sm, SPACING.sm, SPACING.sm)
        layout.setSpacing(SPACING.sm)

        self._accent = QFrame()
        self._accent.setFixedWidth(3)
        layout.addWidget(self._accent)

        self._icon = QLabel()
        self._icon.setFixedSize(16, 16)
        layout.addWidget(self._icon)

        self._message = QLabel("")
        self._message.setWordWrap(True)
        self._message.setMaximumWidth(340)
        layout.addWidget(self._message, 1)

        close_btn = QPushButton()
        close_btn.setObjectName("GhostButton")
        close_btn.setFixedSize(24, 24)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.hide)
        self._close_btn = close_btn
        layout.addWidget(close_btn)
        self.hide()

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._close_btn.setIcon(svg_icon("x", palette.text_tertiary.hex(), size=13))
        self._paint_tone()

    def _paint_tone(self) -> None:
        p = self._palette
        color, icon_name = {
            "success": (p.success.hex(), "check"),
            "warning": (p.warning.hex(), "alert"),
            "danger": (p.danger.hex(), "alert"),
        }.get(self._tone, (p.info.hex(), "info"))
        self._accent.setStyleSheet(f"background-color: {color}; border-radius: 1px;")
        self._icon.setPixmap(render_icon_pixmap(icon_name, color, size=15))

    def show_message(
        self,
        message: str,
        *,
        tone: str = "info",
        duration_ms: int = 3800,
        on_reposition: Callable[[], None] | None = None,
    ) -> None:
        self._tone = tone
        self._message.setText(message)
        self._paint_tone()
        self.adjustSize()
        self.show()
        self.raise_()
        if on_reposition is not None:
            on_reposition()
        self._timer.start(duration_ms)


__all__ = [
    "Banner",
    "KpiCard",
    "RiskGaugeBar",
    "SectionCard",
    "StatusBadge",
    "ToastNotification",
]
