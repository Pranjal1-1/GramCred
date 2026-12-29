"""GramCred theme engine — Light and Dark QSS generation from design tokens.

Covers every Qt widget used across GramCred (including QScrollArea,
QListWidget, QSplitter, QCheckBox, QTextBrowser, QTableCornerButton,
QHeaderView vertical/horizontal, QTabWidget, QMenu, QProgressBar, and
button variants) so both themes achieve equal contrast and polish.
"""

from __future__ import annotations

from enum import Enum
from importlib import import_module
from typing import Any, cast

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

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
                r"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize",
            )
            try:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            finally:
                winreg.CloseKey(key)
            return LIGHT_PALETTE if value == 1 else DARK_PALETTE
        except Exception:
            return LIGHT_PALETTE

    def _apply(self, app: QApplication | None = None) -> None:
        target = app if app is not None else QApplication.instance()
        if not isinstance(target, QApplication):
            return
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

QLabel#SidebarBrandTitle {{
    color: #F8FAFC;
    font-size: {t.size_lg}px;
    font-weight: {t.weight_bold};
    letter-spacing: 0.2px;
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
    padding: {s.sm}px {s.md}px {s.xs}px {s.md}px;
    background: transparent;
}}

QPushButton#SidebarItem {{
    background-color: transparent;
    color: {p.sidebar_text.hex()};
    border: none;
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

QPushButton#SidebarItem[active="true"] {{
    background-color: {p.sidebar_active_bg.css_rgba()};
    color: {p.sidebar_active_text.hex()};
    border-left: 3px solid {p.sidebar_accent.hex()};
    border-top-left-radius: 0px;
    border-bottom-left-radius: 0px;
    font-weight: {t.weight_semibold};
}}

QPushButton#SidebarItem[collapsed="true"] {{
    text-align: center;
    padding: 0;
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
}}

QFrame#SidebarFooter {{
    background-color: transparent;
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

QPushButton#TopBarSearchBtn {{
    background-color: {p.surface_sunken.hex()};
    color: {p.text_secondary.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.md}px;
    padding: 0 {s.md}px;
    font-size: {t.size_sm}px;
    text-align: left;
    min-height: 32px;
    max-height: 32px;
}}

QPushButton#TopBarSearchBtn:hover {{
    border-color: {p.border.hex()};
    color: {p.text_primary.hex()};
    background-color: {p.surface_hover.hex()};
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

QFrame#TopBarUserChip {{
    background-color: {p.surface_sunken.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.md}px;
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

QLabel#StatusBarLabel {{
    color: {p.text_tertiary.hex()};
    font-size: {t.size_xs}px;
    padding: 0 {s.xs}px;
    background: transparent;
}}

/* ── Page Header ── */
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
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox {{
    background-color: {p.surface.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border.hex()};
    border-radius: {r.md}px;
    padding: {s.xs}px {s.md}px;
    min-height: {c.height_md}px;
    selection-background-color: {p.primary_subtle.hex()};
    selection-color: {p.text_primary.hex()};
}}

QLineEdit:hover, QComboBox:hover {{
    border-color: {p.text_tertiary.hex()};
}}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
    border: {FOCUS.width}px solid {p.border_focus.hex()};
}}

QPushButton:focus {{
    border: {FOCUS.width}px solid {p.border_focus.hex()};
}}

QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled {{
    background-color: {p.surface_sunken.hex()};
    color: {p.text_disabled.hex()};
    border-color: {p.border_subtle.hex()};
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

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {p.border.hex()};
    background-color: {p.surface.hex()};
}}

QCheckBox::indicator:checked {{
    background-color: {p.primary.hex()};
    border-color: {p.primary.hex()};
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
