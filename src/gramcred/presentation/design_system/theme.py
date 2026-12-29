"""GramCred theme engine — Light and Dark QSS generation from design tokens.

Covers every Qt widget used across GramCred (including QScrollArea,
QListWidget, QSplitter, QCheckBox, QTextBrowser, QTableCornerButton,
QHeaderView vertical/horizontal, QTabWidget, QMenu, QProgressBar, and
button variants) so both themes achieve equal contrast and polish.
"""

from __future__ import annotations

from enum import Enum
from importlib import import_module
from typing import Any, Protocol, cast, runtime_checkable

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle, QStyleOption, QWidget

from gramcred.presentation.design_system.tokens import (
    CONTROLS,
    DARK_PALETTE,
    FOCUS,
    LIGHT_PALETTE,
    RADII,
    SPACING,
    TYPOGRAPHY,
    ColorPalette,
)


@runtime_checkable
class Themeable(Protocol):
    """Protocol implemented by pages, components, and dialogs supporting live retheming."""

    def apply_theme(self, palette: ColorPalette) -> None: ...


class GramCredStyle(QProxyStyle):
    """Minimal native QProxyStyle providing crisp high-DPI vector checkbox checkmarks.

    Renders ``PE_IndicatorCheckBox`` directly with ``QPainter`` so Light, Dark,
    hover, focus, indeterminate, and disabled states remain sharp at 100%-200% DPI
    and work identically in frozen PyInstaller builds (zero external SVG files).
    """

    def __init__(self, palette: ColorPalette = LIGHT_PALETTE) -> None:
        super().__init__()
        self._palette: ColorPalette = palette

    @property
    def palette_tokens(self) -> ColorPalette:
        return self._palette

    def set_palette_tokens(self, palette: ColorPalette) -> None:
        self._palette = palette

    def drawPrimitive(  # noqa: N802
        self,
        element: QStyle.PrimitiveElement,
        option: QStyleOption,
        painter: QPainter,
        widget: QWidget | None = None,
    ) -> None:
        if element != QStyle.PrimitiveElement.PE_IndicatorCheckBox:
            super().drawPrimitive(element, option, painter, widget)
            return

        p = self._palette
        state = option.state
        enabled = bool(state & QStyle.StateFlag.State_Enabled)
        checked = bool(state & QStyle.StateFlag.State_On)
        indeterminate = bool(state & QStyle.StateFlag.State_NoChange)
        hovered = bool(state & QStyle.StateFlag.State_MouseOver) and enabled
        focused = bool(state & QStyle.StateFlag.State_HasFocus) and enabled

        rect = QRectF(option.rect).adjusted(0.5, 0.5, -0.5, -0.5)
        side = min(rect.width(), rect.height(), 16.0) - (2.0 if focused else 0.0)
        box = QRectF(
            rect.center().x() - side / 2.0,
            rect.center().y() - side / 2.0,
            side,
            side,
        )

        if not enabled:
            fill = QColor(p.border.hex()) if (checked or indeterminate) else QColor(p.surface_sunken.hex())
            border = QColor(p.border_subtle.hex())
            mark_color = QColor(p.text_disabled.hex())
        elif checked or indeterminate:
            fill = QColor(p.primary_hover.hex()) if hovered else QColor(p.primary.hex())
            border = QColor(p.border_focus.hex()) if focused else fill
            mark_color = QColor(p.text_on_primary.hex())
        else:
            fill = QColor(p.surface_hover.hex()) if hovered else QColor(p.surface.hex())
            border = QColor(p.primary.hex()) if (hovered or focused) else QColor(p.border_control.hex())
            mark_color = QColor(p.text_on_primary.hex())

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if focused:
            fc = p.border_focus
            ring_pen = QPen(QColor(fc.r, fc.g, fc.b, 95), 1.5)
            painter.setPen(ring_pen)
            painter.setBrush(QColor(0, 0, 0, 0))
            painter.drawRoundedRect(box.adjusted(-1.0, -1.0, 1.0, 1.0), 4.5, 4.5)

        pen_width = 1.5 if focused else 1.0
        painter.setPen(QPen(border, pen_width))
        painter.setBrush(fill)
        painter.drawRoundedRect(box, 4.0, 4.0)

        if checked:
            check_pen = QPen(mark_color, 2.0)
            check_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            check_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            w = box.width()
            h = box.height()
            poly = QPolygonF([
                QPointF(box.left() + w * 0.22, box.top() + h * 0.52),
                QPointF(box.left() + w * 0.43, box.top() + h * 0.72),
                QPointF(box.left() + w * 0.78, box.top() + h * 0.30),
            ])
            painter.setPen(check_pen)
            painter.drawPolyline(poly)
        elif indeterminate:
            dash_pen = QPen(mark_color, 2.0)
            dash_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            w = box.width()
            cy = box.center().y()
            painter.setPen(dash_pen)
            painter.drawLine(
                QPointF(box.left() + w * 0.24, cy),
                QPointF(box.right() - w * 0.24, cy),
            )

        painter.restore()


_INSTALLED_STYLE: GramCredStyle | None = None


class ThemeMode(Enum):
    """Available theme modes."""

    LIGHT = "light"
    DARK = "dark"
    SYSTEM = "system"


class ThemeEngine(QObject):
    """Manages theme switching and centralized QSS generation."""

    theme_changed = Signal(object)  # emits ColorPalette

    def __init__(self, mode: ThemeMode = ThemeMode.SYSTEM, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._mode = mode
        self._palette = self._resolve_palette()
        self._style: GramCredStyle | None = None

    @property
    def mode(self) -> ThemeMode:
        return self._mode

    @property
    def palette(self) -> ColorPalette:
        return self._palette

    @property
    def is_dark(self) -> bool:
        return self._palette is DARK_PALETTE

    def set_mode(self, mode: ThemeMode) -> None:
        self._mode = mode
        new_palette = self._resolve_palette()
        if new_palette is not self._palette:
            self._palette = new_palette
            self._apply()
            self.theme_changed.emit(self._palette)

    def toggle(self) -> None:
        self.set_mode(ThemeMode.LIGHT if self.is_dark else ThemeMode.DARK)

    def apply_to_app(self, app: QApplication | None = None) -> None:
        self._apply(app)

    def _resolve_palette(self) -> ColorPalette:
        if self._mode == ThemeMode.LIGHT:
            return LIGHT_PALETTE
        if self._mode == ThemeMode.DARK:
            return DARK_PALETTE
        return self._detect_system_theme()

    def _detect_system_theme(self) -> ColorPalette:
        try:
            # winreg is only available on Windows and its attributes are not
            # exposed by mypy's cross-platform typeshed view. Resolve it
            # dynamically so Linux CI can type-check this module while
            # preserving native Windows registry behavior.
            winreg = cast("Any", import_module("winreg"))
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            try:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            finally:
                winreg.CloseKey(key)
            return LIGHT_PALETTE if value == 1 else DARK_PALETTE
        except Exception:
            return LIGHT_PALETTE

    @property
    def active_style(self) -> GramCredStyle | None:
        """Return the installed GramCredStyle proxy instance, if applied."""
        return self._style

    def _apply(self, app: QApplication | None = None) -> None:
        target = app if app is not None else QApplication.instance()
        if not isinstance(target, QApplication):
            return
        global _INSTALLED_STYLE
        if _INSTALLED_STYLE is None:
            _INSTALLED_STYLE = GramCredStyle(self._palette)
            target.setStyle(_INSTALLED_STYLE)
        else:
            _INSTALLED_STYLE.set_palette_tokens(self._palette)
        self._style = _INSTALLED_STYLE
        target.setStyleSheet(self.generate_stylesheet())

    def generate_stylesheet(self) -> str:
        p = self._palette
        t = TYPOGRAPHY
        s = SPACING
        r = RADII
        c = CONTROLS

        return f"""
/* ── GramCred Design System — Calm Precision Fintech ── */

* {{
    font-family: "{t.family}";
    font-size: {t.size_base}px;
    outline: none;
}}

/* ── Main Window & Content Surfaces ── */
QMainWindow, QWidget#CentralContent, QWidget#ContentStack {{
    background-color: {p.background.hex()};
    color: {p.text_primary.hex()};
}}

/* ── Sidebar ── */
QFrame#Sidebar, QWidget#Sidebar {{
    background-color: {p.sidebar_bg.hex()};
    border: none;
    border-right: 1px solid {p.sidebar_border.hex()};
}}

QScrollArea#SidebarScroll, QScrollArea#SidebarScroll > QWidget > QWidget {{
    background-color: {p.sidebar_bg.hex()};
    border: none;
}}

QScrollArea#SidebarScroll QScrollBar:vertical {{
    background: transparent;
    width: 5px;
    margin: 2px 0;
}}

QScrollArea#SidebarScroll QScrollBar::handle:vertical {{
    background-color: {p.sidebar_border.hex()};
    border-radius: 2px;
    min-height: 24px;
}}

QScrollArea#SidebarScroll QScrollBar::handle:vertical:hover {{
    background-color: {p.sidebar_text_muted.hex()};
}}

QScrollArea#SidebarScroll QScrollBar::add-line:vertical,
QScrollArea#SidebarScroll QScrollBar::sub-line:vertical,
QScrollArea#SidebarScroll QScrollBar::add-page:vertical,
QScrollArea#SidebarScroll QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}

QLabel#SidebarBrandTitle {{
    color: #F8FAFC;
    font-size: {t.size_lg}px;
    font-weight: {t.weight_bold};
    background: transparent;
}}

QLabel#SidebarBrandTag {{
    color: {p.sidebar_text_muted.hex()};
    font-size: {t.size_xs}px;
    background: transparent;
}}

QLabel#SidebarSectionLabel {{
    color: {p.sidebar_text_muted.hex()};
    font-size: 10px;
    font-weight: {t.weight_semibold};
    padding: {s.sm + 2}px {s.md}px {s.xs}px {s.md}px;
    background: transparent;
}}

QWidget#SidebarNavContainer, QWidget#SidebarDividerWrap {{
    background-color: transparent;
}}

QFrame#SidebarDivider {{
    background-color: {p.sidebar_border.hex()};
    border: none;
}}

QPushButton#SidebarItem {{
    background-color: transparent;
    color: {p.sidebar_text.hex()};
    border: 1px solid transparent;
    border-left: 3px solid transparent;
    border-radius: {r.md}px;
    padding: 0 {s.md}px;
    text-align: left;
    font-size: {t.size_base}px;
    font-weight: {t.weight_regular};
    min-height: 36px;
    max-height: 36px;
}}

QPushButton#SidebarItem:hover {{
    background-color: {p.sidebar_hover_bg.hex()};
    color: #F8FAFC;
}}

QPushButton#SidebarItem:pressed {{
    background-color: {p.sidebar_active_bg.css_rgba()};
    color: #F8FAFC;
}}

QPushButton#SidebarItem:focus {{
    border: 1px solid {p.sidebar_accent.hex()};
    border-left: 1px solid {p.sidebar_accent.hex()};
    padding: 0 {s.md}px 0 {s.md + 2}px;
}}

QPushButton#SidebarItem[active="true"] {{
    background-color: {p.sidebar_active_bg.css_rgba()};
    color: {p.sidebar_active_text.hex()};
    border: 1px solid transparent;
    border-left: 3px solid {p.sidebar_accent.hex()};
    border-top-left-radius: 0px;
    border-bottom-left-radius: 0px;
    font-weight: {t.weight_semibold};
}}

QPushButton#SidebarItem[active="true"]:hover {{
    background-color: {p.sidebar_active_bg.css_rgba()};
    color: {p.sidebar_active_text.hex()};
}}

QPushButton#SidebarItem[active="true"]:focus {{
    border: 1px solid {p.sidebar_accent.hex()};
    border-left: 3px solid {p.sidebar_accent.hex()};
    border-top-left-radius: 0px;
    border-bottom-left-radius: 0px;
    padding: 0 {s.md}px;
}}

QPushButton#SidebarItem[collapsed="true"] {{
    text-align: center;
    padding: 0 3px 0 1px;
}}

QPushButton#SidebarItem[collapsed="true"]:focus {{
    border: 1px solid {p.sidebar_accent.hex()};
    border-left: 1px solid {p.sidebar_accent.hex()};
    padding: 0 3px 0 3px;
}}

QPushButton#SidebarItem[collapsed="true"][active="true"]:focus {{
    border: 1px solid {p.sidebar_accent.hex()};
    border-left: 3px solid {p.sidebar_accent.hex()};
    border-top-left-radius: 0px;
    border-bottom-left-radius: 0px;
    padding: 0 3px 0 1px;
}}

QPushButton#SidebarCollapseBtn {{
    background-color: transparent;
    color: {p.sidebar_icon.hex()};
    border: 1px solid {p.sidebar_border.hex()};
    border-radius: {r.md}px;
    padding: 0;
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
}}

QPushButton#SidebarCollapseBtn:hover {{
    background-color: {p.sidebar_hover_bg.hex()};
    color: #F8FAFC;
}}

QPushButton#SidebarCollapseBtn:pressed {{
    background-color: {p.sidebar_active_bg.css_rgba()};
}}

QPushButton#SidebarCollapseBtn:focus {{
    border: 1px solid {p.sidebar_accent.hex()};
}}

QFrame#SidebarFooter {{
    background-color: transparent;
    border: none;
    border-top: 1px solid {p.sidebar_border.hex()};
}}

QLabel#SidebarFooterText {{
    color: {p.sidebar_text_muted.hex()};
    font-size: {t.size_xs}px;
    background: transparent;
}}

/* ── Top Bar ── */
QFrame#TopBar, QWidget#TopBar {{
    background-color: {p.surface.hex()};
    border: none;
    border-bottom: 1px solid {p.border_subtle.hex()};
}}

QLabel#BreadcrumbRoot {{
    color: {p.text_tertiary.hex()};
    font-size: {t.size_sm}px;
    font-weight: {t.weight_medium};
    background: transparent;
}}

QLabel#BreadcrumbCurrent {{
    color: {p.text_primary.hex()};
    font-size: {t.size_sm}px;
    font-weight: {t.weight_semibold};
    background: transparent;
}}

QPushButton#TopBarIconBtn {{
    background-color: transparent;
    color: {p.text_secondary.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.md}px;
    padding: 0;
    min-width: 34px;
    max-width: 34px;
    min-height: 34px;
    max-height: 34px;
}}

QPushButton#TopBarIconBtn:hover {{
    background-color: {p.surface_sunken.hex()};
    border-color: {p.border.hex()};
}}

QPushButton#TopBarIconBtn:pressed {{
    background-color: {p.surface_hover.hex()};
}}

QPushButton#TopBarIconBtn:focus {{
    border: 2px solid {p.border_focus.hex()};
}}

QPushButton#TopBarUserBtn {{
    background-color: {p.surface_sunken.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.md}px;
    padding: 0;
    text-align: left;
}}

QPushButton#TopBarUserBtn:hover {{
    background-color: {p.surface_hover.hex()};
    border-color: {p.border.hex()};
}}

QPushButton#TopBarUserBtn:pressed {{
    background-color: {p.surface_sunken.hex()};
    border-color: {p.primary_border.hex()};
}}

QPushButton#TopBarUserBtn:focus {{
    border: 2px solid {p.border_focus.hex()};
}}

QLabel#UserAvatar {{
    background-color: {p.primary.hex()};
    color: {p.text_on_primary.hex()};
    border-radius: 12px;
    font-size: 10px;
    font-weight: {t.weight_bold};
}}

QLabel#UserNameLabel {{
    color: {p.text_primary.hex()};
    font-size: {t.size_sm}px;
    font-weight: {t.weight_semibold};
    background: transparent;
}}

QLabel#UserRoleLabel {{
    color: {p.text_tertiary.hex()};
    font-size: 10px;
    background: transparent;
}}

/* ── Status Bar ── */
QFrame#StatusBar, QWidget#StatusBar {{
    background-color: {p.surface.hex()};
    border: none;
    border-top: 1px solid {p.border_subtle.hex()};
}}

QLabel#StatusBarDot {{
    background: transparent;
}}

QLabel#StatusBarSep {{
    color: {p.border.hex()};
    font-size: {t.size_xs}px;
    padding: 0 {s.xxs}px;
    background: transparent;
}}

QLabel#StatusBarLabel {{
    color: {p.text_tertiary.hex()};
    font-size: {t.size_xs}px;
    padding: 0 {s.xxs}px;
    background: transparent;
}}

QLabel#StatusBarLabel[tone="danger"] {{
    color: {p.danger.hex()};
    font-weight: {t.weight_semibold};
}}

QLabel#StatusBarTransient {{
    color: {p.text_secondary.hex()};
    font-size: {t.size_xs}px;
    padding: 0 {s.md}px;
    background: transparent;
}}

/* ── Page Container & Header ── */
QWidget#PageContainer,
QWidget#PageContainerContent,
QScrollArea#PageContainerScroll,
QScrollArea#PageContainerScroll > QWidget > QWidget {{
    background-color: transparent;
    border: none;
}}

QLabel#PageEyebrow {{
    color: {p.text_tertiary.hex()};
    font-size: 10px;
    font-weight: {t.weight_semibold};
    padding: 0;
    background: transparent;
}}

QLabel#PageTitle {{
    color: {p.text_primary.hex()};
    font-size: {t.size_xl}px;
    font-weight: {t.weight_bold};
    padding: 0;
    background: transparent;
}}

QLabel#PageSubtitle {{
    color: {p.text_secondary.hex()};
    font-size: {t.size_sm}px;
    padding: 0;
    background: transparent;
}}

QLabel#SectionTitle {{
    color: {p.text_primary.hex()};
    font-size: {t.size_md}px;
    font-weight: {t.weight_semibold};
    background: transparent;
}}

/* ── Buttons ── */
QPushButton#PrimaryButton {{
    background-color: {p.primary.hex()};
    color: {p.text_on_primary.hex()};
    border: none;
    border-radius: {r.md}px;
    padding: 0 {s.base}px;
    font-weight: {t.weight_semibold};
    font-size: {t.size_sm}px;
    min-height: {c.height_md}px;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {p.primary_hover.hex()};
}}

QPushButton#PrimaryButton:pressed {{
    background-color: {p.primary_pressed.hex()};
}}

QPushButton#PrimaryButton:disabled {{
    background-color: {p.surface_sunken.hex()};
    color: {p.text_disabled.hex()};
    border: 1px solid {p.border_subtle.hex()};
}}

QPushButton#SecondaryButton {{
    background-color: {p.surface.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border.hex()};
    border-radius: {r.md}px;
    padding: 0 {s.base}px;
    font-weight: {t.weight_medium};
    font-size: {t.size_sm}px;
    min-height: {c.height_md}px;
}}

QPushButton#SecondaryButton:hover {{
    background-color: {p.surface_hover.hex()};
    border-color: {p.text_tertiary.hex()};
}}

QPushButton#SecondaryButton:disabled {{
    background-color: {p.surface_sunken.hex()};
    color: {p.text_disabled.hex()};
    border-color: {p.border_subtle.hex()};
}}

QPushButton#GhostButton {{
    background-color: transparent;
    color: {p.text_secondary.hex()};
    border: none;
    border-radius: {r.md}px;
    padding: 0 {s.sm}px;
    font-size: {t.size_sm}px;
    font-weight: {t.weight_medium};
    min-height: {c.height_sm}px;
}}

QPushButton#GhostButton:hover {{
    background-color: {p.surface_sunken.hex()};
    color: {p.text_primary.hex()};
}}

QPushButton#DangerButton {{
    background-color: {p.danger.hex()};
    color: {p.text_on_danger.hex()};
    border: none;
    border-radius: {r.md}px;
    padding: 0 {s.base}px;
    font-weight: {t.weight_semibold};
    font-size: {t.size_sm}px;
    min-height: {c.height_md}px;
}}

QPushButton#ChipButton {{
    background-color: {p.surface.hex()};
    color: {p.text_secondary.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.lg}px;
    padding: 4px {s.md}px;
    font-size: {t.size_xs}px;
    font-weight: {t.weight_medium};
    min-height: 28px;
}}

QPushButton#ChipButton:hover {{
    background-color: {p.primary_subtle.hex()};
    color: {p.primary.hex()};
    border-color: {p.primary_border.hex()};
}}

/* ── Labels ── */
QLabel {{
    color: {p.text_primary.hex()};
    background: transparent;
}}

QLabel#SecondaryLabel {{
    color: {p.text_secondary.hex()};
}}

QLabel#MutedLabel {{
    color: {p.text_tertiary.hex()};
}}

QLabel#MonoLabel {{
    font-family: {t.family_mono};
    color: {p.text_secondary.hex()};
    font-size: {t.size_sm}px;
}}

/* ── Cards & Containers ── */
QFrame#MetricCard, QFrame#SectionCard {{
    background-color: {p.surface.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.xl}px;
}}

QFrame#BannerInfo {{
    background-color: {p.info_subtle.hex()};
    border: 1px solid {p.primary_border.hex()};
    border-radius: {r.lg}px;
}}

QFrame#BannerWarning {{
    background-color: {p.warning_subtle.hex()};
    border: 1px solid {p.warning.with_alpha(90).css_rgba()};
    border-radius: {r.lg}px;
}}

QFrame#BannerSuccess {{
    background-color: {p.success_subtle.hex()};
    border: 1px solid {p.success.with_alpha(90).css_rgba()};
    border-radius: {r.lg}px;
}}

QFrame#BannerDanger {{
    background-color: {p.danger_subtle.hex()};
    border: 1px solid {p.danger.with_alpha(90).css_rgba()};
    border-radius: {r.lg}px;
}}

QLabel#MetricLabel {{
    color: {p.text_secondary.hex()};
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
}}

QLabel#MetricValue {{
    color: {p.text_primary.hex()};
    font-size: {t.size_xl}px;
    font-weight: {t.weight_bold};
}}

QLabel#MetricDelta {{
    color: {p.text_tertiary.hex()};
    font-size: {t.size_xs}px;
}}

/* ── Badges ── */
QLabel#RiskLow, QLabel#BadgeSuccess {{
    color: {p.success.hex()};
    background-color: {p.success_subtle.hex()};
    border: 1px solid {p.success.with_alpha(64).css_rgba()};
    border-radius: {r.md}px;
    padding: 3px 9px;
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
}}

QLabel#RiskMedium, QLabel#BadgeWarning {{
    color: {p.warning.hex()};
    background-color: {p.warning_subtle.hex()};
    border: 1px solid {p.warning.with_alpha(64).css_rgba()};
    border-radius: {r.md}px;
    padding: 3px 9px;
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
}}

QLabel#RiskHigh, QLabel#BadgeDanger {{
    color: {p.danger.hex()};
    background-color: {p.danger_subtle.hex()};
    border: 1px solid {p.danger.with_alpha(64).css_rgba()};
    border-radius: {r.md}px;
    padding: 3px 9px;
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
}}

QLabel#BadgeInfo {{
    color: {p.info.hex()};
    background-color: {p.info_subtle.hex()};
    border: 1px solid {p.info.with_alpha(64).css_rgba()};
    border-radius: {r.md}px;
    padding: 3px 9px;
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
}}

QLabel#BadgeNeutral {{
    color: {p.text_secondary.hex()};
    background-color: {p.surface_sunken.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.md}px;
    padding: 3px 9px;
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
}}

/* ── FinancialValue & RiskBadge (Phase D2) ── */
QLabel#FinancialValue {{
    color: {p.text_primary.hex()};
    background: transparent;
}}

QLabel#FinancialValue[tone="success"] {{
    color: {p.success.hex()};
}}

QLabel#FinancialValue[tone="danger"] {{
    color: {p.danger.hex()};
}}

QLabel#FinancialValue[tone="neutral"] {{
    color: {p.text_secondary.hex()};
}}

QLabel#FinancialValue[tone="muted"] {{
    color: {p.text_tertiary.hex()};
}}

QFrame#RiskBadgeLow {{
    background-color: {p.success_subtle.hex()};
    border: 1px solid {p.success.with_alpha(90).css_rgba()};
    border-radius: {r.md}px;
}}

QFrame#RiskBadgeLow QLabel#RiskBadgeText {{
    color: {p.success.hex()};
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
    background: transparent;
}}

QFrame#RiskBadgeMedium {{
    background-color: {p.warning_subtle.hex()};
    border: 1px solid {p.warning.with_alpha(90).css_rgba()};
    border-radius: {r.md}px;
}}

QFrame#RiskBadgeMedium QLabel#RiskBadgeText {{
    color: {p.warning.hex()};
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
    background: transparent;
}}

QFrame#RiskBadgeHigh {{
    background-color: {p.danger_subtle.hex()};
    border: 1px solid {p.danger.with_alpha(90).css_rgba()};
    border-radius: {r.md}px;
}}

QFrame#RiskBadgeHigh QLabel#RiskBadgeText {{
    color: {p.danger.hex()};
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
    background: transparent;
}}

QFrame#RiskBadgeNeutral {{
    background-color: {p.surface_sunken.hex()};
    border: 1px solid {p.border.hex()};
    border-radius: {r.md}px;
}}

QFrame#RiskBadgeNeutral QLabel#RiskBadgeText {{
    color: {p.text_secondary.hex()};
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
    background: transparent;
}}

QLabel#DateRangeError {{
    color: {p.danger.hex()};
    font-size: {t.size_xs}px;
    font-weight: {t.weight_medium};
    background: transparent;
}}

/* ── Toast Notification ── */
QFrame#ToastFrame {{
    background-color: {p.surface_elevated.hex()};
    border: 1px solid {p.border.hex()};
    border-radius: {r.lg}px;
}}

/* ── Scroll Areas & Scrollbars ── */
QScrollArea {{
    border: none;
    background: transparent;
}}

QScrollArea > QWidget > QWidget {{
    background: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px 0;
}}

QScrollBar::handle:vertical {{
    background: {p.border.hex()};
    border-radius: 4px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background: {p.text_tertiary.hex()};
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 0 2px;
}}

QScrollBar::handle:horizontal {{
    background: {p.border.hex()};
    border-radius: 4px;
    min-width: 28px;
}}

QScrollBar::add-line, QScrollBar::sub-line,
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
    height: 0;
}}

QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
}}

/* ── Splitter ── */
QSplitter::handle {{
    background-color: transparent;
}}

QSplitter::handle:horizontal {{
    width: 8px;
}}

QSplitter::handle:vertical {{
    height: 8px;
}}

/* ── Inputs, Lists, Text Views & Selectors ── */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateEdit {{
    background-color: {p.surface.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border_control.hex()};
    border-radius: {r.md}px;
    padding: {s.xs}px {s.md}px;
    min-height: {c.height_md}px;
    selection-background-color: {p.primary_subtle.hex()};
    selection-color: {p.text_primary.hex()};
}}

QLineEdit:hover, QComboBox:hover, QDateEdit:hover {{
    border-color: {p.primary.hex()};
}}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateEdit:focus {{
    border: {FOCUS.width}px solid {p.border_focus.hex()};
}}

QPushButton:focus {{
    border: {FOCUS.width}px solid {p.border_focus.hex()};
}}

QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled, QDateEdit:disabled {{
    background-color: {p.surface_sunken.hex()};
    color: {p.text_disabled.hex()};
    border-color: {p.border_subtle.hex()};
}}

QDateEdit {{
    padding: {s.xs}px 6px {s.xs}px {s.sm + 2}px;
}}

QDateEdit::drop-down {{
    border: none;
    width: 22px;
}}

QCalendarWidget QWidget {{
    background-color: {p.surface_elevated.hex()};
    color: {p.text_primary.hex()};
}}

QCalendarWidget QToolButton {{
    color: {p.text_primary.hex()};
    background-color: transparent;
    border-radius: {r.sm}px;
    padding: 4px 8px;
}}

QCalendarWidget QToolButton:hover {{
    background-color: {p.surface_hover.hex()};
}}

QCalendarWidget QAbstractItemView:enabled {{
    background-color: {p.surface.hex()};
    color: {p.text_primary.hex()};
    selection-background-color: {p.primary.hex()};
    selection-color: {p.text_on_primary.hex()};
}}

QTextBrowser {{
    background-color: {p.surface.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.lg}px;
    padding: {s.sm}px;
    selection-background-color: {p.primary_subtle.hex()};
    selection-color: {p.text_primary.hex()};
}}

QListWidget {{
    background-color: {p.surface.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.lg}px;
    padding: {s.xs}px;
    outline: none;
}}

QListWidget::item {{
    padding: {s.sm}px {s.md}px;
    border-radius: {r.md}px;
    margin: 1px 0;
    color: {p.text_primary.hex()};
}}

QListWidget::item:hover {{
    background-color: {p.surface_hover.hex()};
}}

QListWidget::item:selected {{
    background-color: {p.primary_subtle.hex()};
    color: {p.primary.hex()};
    font-weight: {t.weight_semibold};
}}

QComboBox::drop-down {{
    border: none;
    width: 26px;
}}

QComboBox QAbstractItemView {{
    background-color: {p.surface_elevated.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border.hex()};
    border-radius: {r.md}px;
    padding: 4px;
    selection-background-color: {p.primary_subtle.hex()};
    selection-color: {p.text_primary.hex()};
}}

QCheckBox {{
    color: {p.text_primary.hex()};
    spacing: {s.sm}px;
    background: transparent;
}}

QCheckBox:disabled {{
    color: {p.text_disabled.hex()};
}}

/* ── Tables (Fixes Dark Mode white headers & corner button) ── */
QTableWidget, QTableView {{
    background-color: {p.surface.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.lg}px;
    gridline-color: {p.border_subtle.hex()};
    alternate-background-color: {p.surface_hover.hex()};
    selection-background-color: {p.primary_subtle.hex()};
    selection-color: {p.text_primary.hex()};
}}

QTableWidget::item, QTableView::item {{
    padding: 6px {s.md}px;
    border-bottom: 1px solid {p.border_subtle.hex()};
}}

QTableWidget::item:selected, QTableView::item:selected {{
    background-color: {p.primary_subtle.hex()};
    color: {p.text_primary.hex()};
}}

QHeaderView {{
    background-color: {p.surface_sunken.hex()};
    border: none;
}}

QHeaderView::section {{
    background-color: {p.surface_sunken.hex()};
    color: {p.text_secondary.hex()};
    border: none;
    border-bottom: 1px solid {p.border.hex()};
    padding: 8px {s.md}px;
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
}}

QHeaderView::section:vertical {{
    background-color: {p.surface_sunken.hex()};
    color: {p.text_tertiary.hex()};
    border-right: 1px solid {p.border_subtle.hex()};
    border-bottom: 1px solid {p.border_subtle.hex()};
    padding: 4px {s.sm}px;
}}

QTableCornerButton::section {{
    background-color: {p.surface_sunken.hex()};
    border: none;
    border-bottom: 1px solid {p.border.hex()};
    border-right: 1px solid {p.border_subtle.hex()};
}}

/* ── Progress Bar ── */
QProgressBar {{
    background-color: {p.surface_sunken.hex()};
    border: none;
    border-radius: 4px;
    height: 8px;
    text-align: center;
    color: {p.text_secondary.hex()};
    font-size: 10px;
}}

QProgressBar::chunk {{
    background-color: {p.primary.hex()};
    border-radius: 4px;
}}

/* ── Dialogs, Menus & Tabs ── */
QDialog {{
    background-color: {p.background.hex()};
    color: {p.text_primary.hex()};
}}

QMenu {{
    background-color: {p.surface_elevated.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border.hex()};
    border-radius: {r.md}px;
    padding: 4px;
}}

QMenu::item {{
    padding: 6px 14px;
    border-radius: 4px;
}}

QMenu::item:selected {{
    background-color: {p.primary_subtle.hex()};
    color: {p.primary.hex()};
}}

QMenu::item:disabled {{
    color: {p.text_secondary.hex()};
    background-color: transparent;
}}

QMenu::separator {{
    height: 1px;
    background-color: {p.border_subtle.hex()};
    margin: 4px 8px;
}}

QTabWidget::pane {{
    border: 1px solid {p.border_subtle.hex()};
    background-color: {p.surface.hex()};
    border-radius: {r.lg}px;
    top: -1px;
}}

QTabBar::tab {{
    background-color: transparent;
    color: {p.text_secondary.hex()};
    padding: {s.sm}px {s.base}px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: {t.weight_medium};
}}

QTabBar::tab:hover {{
    color: {p.text_primary.hex()};
}}

QTabBar::tab:selected {{
    color: {p.primary.hex()};
    border-bottom: 2px solid {p.primary.hex()};
    font-weight: {t.weight_semibold};
}}

/* ── Tooltips ── */
QToolTip {{
    background-color: {p.surface_elevated.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border.hex()};
    border-radius: {r.sm}px;
    padding: {s.xs}px {s.sm}px;
    font-size: {t.size_sm}px;
}}
"""
