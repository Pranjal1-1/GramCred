"""GramCred theme engine — light/dark theme management.

Generates QSS stylesheets from design tokens and manages runtime
theme switching without restarting the application.
"""

from __future__ import annotations

from enum import Enum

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
    """Manages theme switching and QSS generation.

    Emits `theme_changed` when the active palette changes,
    allowing widgets to update without application restart.
    """

    theme_changed = Signal(object)  # emits ColorPalette

    def __init__(self, mode: ThemeMode = ThemeMode.SYSTEM, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._mode = mode
        self._palette = self._resolve_palette()

    @property
    def mode(self) -> ThemeMode:
        """Current theme mode setting."""
        return self._mode

    @property
    def palette(self) -> ColorPalette:
        """Active color palette."""
        return self._palette

    @property
    def is_dark(self) -> bool:
        """Whether the active palette is dark."""
        return self._palette is DARK_PALETTE

    def set_mode(self, mode: ThemeMode) -> None:
        """Switch theme mode and apply globally."""
        self._mode = mode
        new_palette = self._resolve_palette()
        if new_palette is not self._palette:
            self._palette = new_palette
            self._apply()
            self.theme_changed.emit(self._palette)

    def toggle(self) -> None:
        """Toggle between light and dark."""
        if self.is_dark:
            self.set_mode(ThemeMode.LIGHT)
        else:
            self.set_mode(ThemeMode.DARK)

    def apply_to_app(self, app: QApplication | None = None) -> None:
        """Apply the current theme to the application."""
        self._apply(app)

    def _resolve_palette(self) -> ColorPalette:
        """Resolve the active palette from the mode setting."""
        if self._mode == ThemeMode.LIGHT:
            return LIGHT_PALETTE
        if self._mode == ThemeMode.DARK:
            return DARK_PALETTE
        # System: detect OS preference
        return self._detect_system_theme()

    def _detect_system_theme(self) -> ColorPalette:
        """Detect the OS theme preference."""
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            winreg.CloseKey(key)
            return LIGHT_PALETTE if value == 1 else DARK_PALETTE
        except Exception:
            return LIGHT_PALETTE

    def _apply(self, app: QApplication | None = None) -> None:
        """Apply QSS stylesheet to the running application."""
        target = app if app is not None else QApplication.instance()
        if not isinstance(target, QApplication):
            return
        qss = self.generate_stylesheet()
        target.setStyleSheet(qss)

    def generate_stylesheet(self) -> str:
        """Generate the complete QSS stylesheet from current tokens."""
        p = self._palette
        t = TYPOGRAPHY
        s = SPACING
        r = RADII
        c = CONTROLS

        return f"""
/* ── GramCred Design System — Generated QSS ── */

* {{
    font-family: "{t.family}";
    font-size: {t.size_base}px;
    outline: none;
}}

/* ── Main Window ── */
QMainWindow {{
    background-color: {p.background.hex()};
}}

/* ── Central Content Area ── */
QWidget#CentralContent {{
    background-color: {p.background.hex()};
}}

QWidget#ContentStack {{
    background-color: {p.background.hex()};
}}

/* ── Sidebar ── */
QWidget#Sidebar {{
    background-color: {p.sidebar_bg.hex()};
    border: none;
    min-width: {c.sidebar_width}px;
    max-width: {c.sidebar_width}px;
}}

QWidget#SidebarCollapsed {{
    background-color: {p.sidebar_bg.hex()};
    border: none;
    min-width: {c.sidebar_collapsed_width}px;
    max-width: {c.sidebar_collapsed_width}px;
}}

QPushButton#SidebarItem {{
    background-color: transparent;
    color: {p.sidebar_text.hex()};
    border: none;
    border-radius: {r.md}px;
    padding: {s.sm}px {s.md}px;
    text-align: left;
    font-size: {t.size_base}px;
    font-weight: {t.weight_regular};
}}

QPushButton#SidebarItem:hover {{
    background-color: {p.sidebar_hover_bg.hex()};
}}

QPushButton#SidebarItem[active="true"] {{
    background-color: {p.sidebar_active_bg.rgba_str()};
    color: {p.text_on_primary.hex()};
    font-weight: {t.weight_medium};
}}

/* ── Top Bar ── */
QWidget#TopBar {{
    background-color: {p.surface.hex()};
    border-bottom: 1px solid {p.border_subtle.hex()};
    min-height: {c.topbar_height}px;
    max-height: {c.topbar_height}px;
}}

/* ── Status Bar ── */
QWidget#StatusBar {{
    background-color: {p.surface_sunken.hex()};
    border-top: 1px solid {p.border_subtle.hex()};
    min-height: {c.statusbar_height}px;
    max-height: {c.statusbar_height}px;
}}

QLabel#StatusBarLabel {{
    color: {p.text_tertiary.hex()};
    font-size: {t.size_xs}px;
    padding: 0 {s.sm}px;
}}

/* ── Page Header ── */
QLabel#PageTitle {{
    color: {p.text_primary.hex()};
    font-size: {t.size_xl}px;
    font-weight: {t.weight_semibold};
    padding: 0;
}}

QLabel#PageSubtitle {{
    color: {p.text_secondary.hex()};
    font-size: {t.size_sm}px;
    padding: 0;
}}

/* ── Buttons ── */
QPushButton#PrimaryButton {{
    background-color: {p.primary.hex()};
    color: {p.text_on_primary.hex()};
    border: none;
    border-radius: {r.md}px;
    padding: {s.sm}px {s.base}px;
    font-weight: {t.weight_medium};
    min-height: {c.height_md}px;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {p.primary_hover.hex()};
}}

QPushButton#PrimaryButton:pressed {{
    background-color: {p.primary_pressed.hex()};
}}

QPushButton#SecondaryButton {{
    background-color: transparent;
    color: {p.text_primary.hex()};
    border: 1px solid {p.border.hex()};
    border-radius: {r.md}px;
    padding: {s.sm}px {s.base}px;
    font-weight: {t.weight_medium};
    min-height: {c.height_md}px;
}}

QPushButton#SecondaryButton:hover {{
    background-color: {p.surface_sunken.hex()};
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

/* ── Scroll Areas ── */
QScrollArea {{
    border: none;
    background: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 0;
}}

QScrollBar::handle:vertical {{
    background: {p.text_disabled.hex()};
    border-radius: 4px;
    min-height: 32px;
}}

QScrollBar::handle:vertical:hover {{
    background: {p.text_tertiary.hex()};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}

/* ── Focus Ring ── */
*:focus {{
    outline: none;
}}

QPushButton:focus, QLineEdit:focus, QComboBox:focus {{
    border: {FOCUS.width}px solid {p.border_focus.hex()};
}}

/* ── Inputs & Selectors ── */
QLineEdit, QTextEdit, QComboBox {{
    background-color: {p.surface.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border.hex()};
    border-radius: {r.md}px;
    padding: {s.xs}px {s.sm}px;
    min-height: {c.height_md}px;
}}

QLineEdit:disabled, QTextEdit:disabled, QComboBox:disabled {{
    background-color: {p.surface_sunken.hex()};
    color: {p.text_disabled.hex()};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {p.surface_elevated.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border.hex()};
    selection-background-color: {p.primary_subtle.hex()};
    selection-color: {p.text_primary.hex()};
}}

/* ── Tables ── */
QTableWidget {{
    background-color: {p.surface.hex()};
    color: {p.text_primary.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.md}px;
    gridline-color: {p.border_subtle.hex()};
    alternate-background-color: {p.surface_sunken.hex()};
}}

QTableWidget::item {{
    padding: {s.xs}px {s.sm}px;
}}

QTableWidget::item:selected {{
    background-color: {p.primary_subtle.hex()};
    color: {p.text_primary.hex()};
}}

QHeaderView::section {{
    background-color: {p.surface_sunken.hex()};
    color: {p.text_secondary.hex()};
    border: none;
    border-bottom: 1px solid {p.border.hex()};
    padding: {s.sm}px;
    font-size: {t.size_xs}px;
    font-weight: {t.weight_semibold};
}}

/* ── Dialogs & Tabs ── */
QDialog {{
    background-color: {p.background.hex()};
}}

QTabWidget::pane {{
    border: 1px solid {p.border_subtle.hex()};
    background-color: {p.surface.hex()};
    border-radius: {r.md}px;
}}

QTabBar::tab {{
    background-color: transparent;
    color: {p.text_secondary.hex()};
    padding: {s.sm}px {s.base}px;
    border-bottom: 2px solid transparent;
}}

QTabBar::tab:selected {{
    color: {p.primary.hex()};
    border-bottom: 2px solid {p.primary.hex()};
    font-weight: {t.weight_medium};
}}

/* ── Metric Cards & Risk Badges ── */
QFrame#MetricCard {{
    background-color: {p.surface.hex()};
    border: 1px solid {p.border_subtle.hex()};
    border-radius: {r.lg}px;
    padding: {s.md}px;
}}

QLabel#MetricLabel {{
    color: {p.text_secondary.hex()};
    font-size: {t.size_xs}px;
    font-weight: {t.weight_medium};
}}

QLabel#MetricValue {{
    color: {p.text_primary.hex()};
    font-size: {t.size_xl}px;
    font-weight: {t.weight_semibold};
}}

QLabel#RiskLow {{
    color: {p.risk_low.hex()};
    font-weight: {t.weight_semibold};
}}

QLabel#RiskMedium {{
    color: {p.risk_medium.hex()};
    font-weight: {t.weight_semibold};
}}

QLabel#RiskHigh {{
    color: {p.risk_high.hex()};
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
