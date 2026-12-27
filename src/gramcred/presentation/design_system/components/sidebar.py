"""GramCred grouped, collapsible sidebar navigation component.

Fixes the Light-Mode transparent-background bug by using QFrame with
``WA_StyledBackground`` and a styled ``SidebarScroll`` viewport. Replaces
raw Unicode emoji glyphs with crisp theme-reactive SVG vector icons.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gramcred import __version__
from gramcred.presentation.design_system.icons import render_icon_pixmap, svg_icon
from gramcred.presentation.design_system.tokens import (
    CONTROLS,
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QKeyEvent


@dataclass(frozen=True)
class NavItem:
    """Navigation item definition."""

    key: str
    label: str
    icon_name: str
    section: str
    future: bool = False


NAV_SECTIONS: tuple[str, ...] = (
    "OVERVIEW",
    "PORTFOLIO",
    "INTELLIGENCE",
    "RESOURCES",
    "SYSTEM",
)

NAV_ITEMS: list[NavItem] = [
    NavItem(key="dashboard", label="Dashboard", icon_name="dashboard", section="OVERVIEW"),
    NavItem(key="enterprises", label="Enterprises", icon_name="enterprises", section="PORTFOLIO"),
    NavItem(key="financials", label="Financials", icon_name="financials", section="PORTFOLIO"),
    NavItem(key="documents", label="Documents", icon_name="documents", section="PORTFOLIO"),
    NavItem(key="forecasting", label="Forecasting", icon_name="forecasting", section="INTELLIGENCE"),
    NavItem(key="risk", label="Risk", icon_name="risk", section="INTELLIGENCE"),
    NavItem(key="analytics", label="Analytics", icon_name="analytics", section="INTELLIGENCE"),
    NavItem(key="reports", label="Reports", icon_name="reports", section="INTELLIGENCE"),
    NavItem(key="ai", label="AI Assistant", icon_name="ai", section="INTELLIGENCE"),
    NavItem(key="knowledge", label="Knowledge", icon_name="knowledge", section="RESOURCES"),
    NavItem(key="admin", label="Administration", icon_name="admin", section="SYSTEM"),
    NavItem(key="settings", label="Settings", icon_name="settings", section="SYSTEM"),
]

NAV_DISPLAY_TITLES: dict[str, str] = {item.key: item.label for item in NAV_ITEMS}

# Authoritative Ctrl+1..9 shortcut mapping derived directly from visual NAV_ITEMS order (SH-01).
NAV_SHORTCUTS: dict[str, str] = {
    item.key: f"Ctrl+{index}"
    for index, item in enumerate((i for i in NAV_ITEMS if not i.future), 1)
    if index <= 9
}


def get_nav_shortcut(key: str) -> str | None:
    """Return the Ctrl+1..9 shortcut assigned to a navigation key, if any."""
    return NAV_SHORTCUTS.get(key)


class SidebarButton(QPushButton):
    """Individual vector-icon navigation button in the sidebar."""

    focus_move_requested = Signal(str, str)

    def __init__(self, item: NavItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.nav_item = item
        self._shortcut = get_nav_shortcut(item.key)
        self.setObjectName("SidebarItem")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._active = False
        self._collapsed = False
        self._palette: ColorPalette = LIGHT_PALETTE

        self.setText(f"  {item.label}")
        self.setIconSize(QSize(CONTROLS.icon_md, CONTROLS.icon_md))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._apply_accessibility()

        if item.future:
            self.setEnabled(False)

        self._refresh_visuals()

    @property
    def active(self) -> bool:
        return self._active

    @active.setter
    def active(self, value: bool) -> None:
        self._active = value
        self.setProperty("active", value)
        self._apply_accessibility()
        self._refresh_visuals()

    @property
    def shortcut_hint(self) -> str | None:
        return self._shortcut

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        self.setProperty("collapsed", collapsed)
        self.setText("" if collapsed else f"  {self.nav_item.label}")
        self._apply_accessibility()
        self._refresh_visuals()

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._refresh_visuals()

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Down:
            self.focus_move_requested.emit(self.nav_item.key, "next")
            event.accept()
            return
        if key == Qt.Key.Key_Up:
            self.focus_move_requested.emit(self.nav_item.key, "prev")
            event.accept()
            return
        if key == Qt.Key.Key_Home:
            self.focus_move_requested.emit(self.nav_item.key, "first")
            event.accept()
            return
        if key == Qt.Key.Key_End:
            self.focus_move_requested.emit(self.nav_item.key, "last")
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def _apply_accessibility(self) -> None:
        item = self.nav_item
        self.setAccessibleName(item.label)
        if item.future:
            desc = f"{item.label} — coming in a future release"
            tooltip = desc
        else:
            shortcut_suffix = f" ({self._shortcut})" if self._shortcut else ""
            state_suffix = ", current page" if self._active else ""
            desc = f"Navigate to {item.label}{shortcut_suffix}{state_suffix}"
            tooltip = f"{item.label}{shortcut_suffix}"
        self.setAccessibleDescription(desc)
        self.setToolTip(tooltip)

    def _refresh_visuals(self) -> None:
        icon_color = (
            self._palette.sidebar_accent.hex()
            if self._active
            else self._palette.sidebar_icon.hex()
        )
        self.setIcon(svg_icon(self.nav_item.icon_name, icon_color, size=CONTROLS.icon_md))
        self.style().unpolish(self)
        self.style().polish(self)


class Sidebar(QFrame):
    """Grouped, collapsible primary navigation sidebar."""

    navigation_requested = Signal(str)
    collapsed_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setAccessibleName("Primary navigation")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._buttons: dict[str, SidebarButton] = {}
        self._ordered_keys: list[str] = []
        self._section_labels: list[QLabel] = []
        self._section_dividers: list[QWidget] = []
        self._active_key: str = "dashboard"
        self._collapsed = False
        self._palette: ColorPalette = LIGHT_PALETTE

        self.setFixedWidth(CONTROLS.sidebar_width)
        self._setup_ui()
        self.apply_theme(self._palette)

    @property
    def is_collapsed(self) -> bool:
        return self._collapsed

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.sm, SPACING.md, SPACING.sm, SPACING.sm)
        layout.setSpacing(SPACING.xs)

        # Brand Header: single QBoxLayout switches direction without reparenting widgets (SH-07).
        self._brand_header = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._brand_header.setContentsMargins(SPACING.xs, 0, 0, SPACING.xs)
        self._brand_header.setSpacing(SPACING.sm)

        self._brand_icon = QLabel()
        self._brand_icon.setFixedSize(28, 28)
        self._brand_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._brand_icon.setAccessibleName("GramCred logo")
        self._brand_header.addWidget(self._brand_icon, 0, Qt.AlignmentFlag.AlignVCenter)

        self._brand_text_wrap = QWidget()
        brand_col = QVBoxLayout(self._brand_text_wrap)
        brand_col.setContentsMargins(0, 0, 0, 0)
        brand_col.setSpacing(0)

        brand_title = QLabel("GramCred")
        brand_title.setObjectName("SidebarBrandTitle")
        brand_col.addWidget(brand_title)

        brand_tag = QLabel("Financial Intelligence")
        brand_tag.setObjectName("SidebarBrandTag")
        brand_col.addWidget(brand_tag)

        self._brand_header.addWidget(self._brand_text_wrap, 1)

        self._collapse_btn = QPushButton()
        self._collapse_btn.setObjectName("SidebarCollapseBtn")
        self._collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._collapse_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._collapse_btn.clicked.connect(self.toggle_collapsed)
        self._brand_header.addWidget(self._collapse_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self._update_collapse_btn_a11y()

        layout.addLayout(self._brand_header)

        # Navigation Scroll Area (styled explicitly so viewport matches sidebar_bg)
        scroll = QScrollArea()
        scroll.setObjectName("SidebarScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.viewport().setAutoFillBackground(False)

        nav_container = QWidget()
        nav_container.setObjectName("SidebarNavContainer")
        nav_container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, SPACING.xs, 0, SPACING.xs)
        nav_layout.setSpacing(2)

        first_section = True
        for section in NAV_SECTIONS:
            items = [i for i in NAV_ITEMS if i.section == section]
            if not items:
                continue
            if not first_section:
                divider_wrap = QWidget()
                divider_wrap.setObjectName("SidebarDividerWrap")
                divider_lay = QVBoxLayout(divider_wrap)
                divider_lay.setContentsMargins(SPACING.sm, SPACING.xs + 2, SPACING.sm, SPACING.xs + 2)
                divider_lay.setSpacing(0)
                divider = QFrame()
                divider.setObjectName("SidebarDivider")
                divider.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                divider.setFrameShape(QFrame.Shape.NoFrame)
                divider.setFixedHeight(1)
                divider_lay.addWidget(divider)
                divider_wrap.setVisible(False)
                self._section_dividers.append(divider_wrap)
                nav_layout.addWidget(divider_wrap)
            first_section = False

            sec_lbl = QLabel(section)
            sec_lbl.setObjectName("SidebarSectionLabel")
            self._section_labels.append(sec_lbl)
            nav_layout.addWidget(sec_lbl)
            for item in items:
                btn = SidebarButton(item)
                btn.clicked.connect(lambda checked=False, k=item.key: self._on_nav_click(k))
                btn.focus_move_requested.connect(self._on_focus_move_requested)
                self._buttons[item.key] = btn
                self._ordered_keys.append(item.key)
                nav_layout.addWidget(btn)

        nav_layout.addStretch()
        scroll.setWidget(nav_container)
        layout.addWidget(scroll, 1)

        # Establish predictable keyboard tab order: collapse toggle -> visual nav buttons.
        prev_widget: QWidget = self._collapse_btn
        for key in self._ordered_keys:
            btn = self._buttons[key]
            QWidget.setTabOrder(prev_widget, btn)
            prev_widget = btn

        # Simplified Footer: avoid duplicating full encryption status shown in StatusBar (SH-08).
        footer = QFrame()
        footer.setObjectName("SidebarFooter")
        footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        footer_tooltip = f"Local data encrypted at rest (AES-256-GCM) · GramCred v{__version__}"
        footer.setToolTip(footer_tooltip)
        footer.setAccessibleName(f"GramCred version {__version__}, AES-256-GCM encryption")
        self._footer_layout = QHBoxLayout(footer)
        self._footer_layout.setContentsMargins(SPACING.sm, SPACING.sm, SPACING.sm, SPACING.xs)
        self._footer_layout.setSpacing(SPACING.xs)

        self._lock_icon = QLabel()
        self._lock_icon.setFixedSize(16, 16)
        self._lock_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lock_icon.setToolTip(footer_tooltip)
        self._lock_icon.setAccessibleName("Encrypted storage indicator")
        self._footer_layout.addWidget(self._lock_icon)

        self._footer_text = QLabel(f"v{__version__}")
        self._footer_text.setObjectName("SidebarFooterText")
        self._footer_text.setToolTip(footer_tooltip)
        self._footer_layout.addWidget(self._footer_text, 1)
        layout.addWidget(footer)

        self._update_active("dashboard")

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        self.setFixedWidth(
            CONTROLS.sidebar_collapsed_width if collapsed else CONTROLS.sidebar_width
        )
        self._brand_text_wrap.setVisible(not collapsed)
        self._footer_text.setVisible(not collapsed)
        for lbl in self._section_labels:
            lbl.setVisible(not collapsed)
        for divider in self._section_dividers:
            divider.setVisible(collapsed)
        for btn in self._buttons.values():
            btn.set_collapsed(collapsed)
        self._update_collapse_btn_a11y()

        # Flip layout direction in place — never remove/re-add _collapse_btn.
        if collapsed:
            self._brand_header.setDirection(QBoxLayout.Direction.TopToBottom)
            self._brand_header.setContentsMargins(0, 0, 0, SPACING.xs)
            self._brand_header.setStretchFactor(self._brand_text_wrap, 0)
            self._brand_header.setAlignment(self._brand_icon, Qt.AlignmentFlag.AlignHCenter)
            self._brand_header.setAlignment(self._collapse_btn, Qt.AlignmentFlag.AlignHCenter)
            self._footer_layout.setContentsMargins(0, SPACING.sm, 0, SPACING.xs)
            self._footer_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        else:
            self._brand_header.setDirection(QBoxLayout.Direction.LeftToRight)
            self._brand_header.setContentsMargins(SPACING.xs, 0, 0, SPACING.xs)
            self._brand_header.setStretchFactor(self._brand_text_wrap, 1)
            self._brand_header.setAlignment(self._brand_icon, Qt.AlignmentFlag.AlignVCenter)
            self._brand_header.setAlignment(self._collapse_btn, Qt.AlignmentFlag.AlignVCenter)
            self._footer_layout.setContentsMargins(SPACING.sm, SPACING.sm, SPACING.sm, SPACING.xs)
            self._footer_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self._refresh_icons()
        self.collapsed_changed.emit(collapsed)

    def _update_collapse_btn_a11y(self) -> None:
        if self._collapsed:
            self._collapse_btn.setAccessibleName("Expand sidebar")
            self._collapse_btn.setAccessibleDescription("Expand primary navigation sidebar (Ctrl+B)")
            self._collapse_btn.setToolTip("Expand sidebar (Ctrl+B)")
        else:
            self._collapse_btn.setAccessibleName("Collapse sidebar")
            self._collapse_btn.setAccessibleDescription("Collapse primary navigation sidebar (Ctrl+B)")
            self._collapse_btn.setToolTip("Collapse sidebar (Ctrl+B)")

    def _on_focus_move_requested(self, current_key: str, direction: str) -> None:
        enabled = [k for k in self._ordered_keys if self._buttons[k].isEnabled()]
        if not enabled:
            return
        if direction == "first":
            target = enabled[0]
        elif direction == "last":
            target = enabled[-1]
        else:
            try:
                idx = enabled.index(current_key)
            except ValueError:
                return
            delta = 1 if direction == "next" else -1
            target = enabled[(idx + delta) % len(enabled)]
        self._buttons[target].setFocus(Qt.FocusReason.TabFocusReason)

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._refresh_icons()
        for btn in self._buttons.values():
            btn.apply_theme(palette)

    def _refresh_icons(self) -> None:
        p = self._palette
        self._brand_icon.setPixmap(
            render_icon_pixmap("brand", p.sidebar_accent.hex(), size=26)
        )
        self._lock_icon.setPixmap(
            render_icon_pixmap("shield_check", p.success.hex(), size=14)
        )
        chevron = "chevron_right" if self._collapsed else "panel_left"
        self._collapse_btn.setIcon(svg_icon(chevron, p.sidebar_icon.hex(), size=15))

    def _on_nav_click(self, key: str) -> None:
        self._update_active(key)
        self.navigation_requested.emit(key)

    def _update_active(self, key: str) -> None:
        for k, btn in self._buttons.items():
            btn.active = k == key
        self._active_key = key

    def set_active(self, key: str) -> None:
        if key in self._buttons:
            self._update_active(key)
