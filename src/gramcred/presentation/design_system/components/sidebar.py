"""GramCred grouped, collapsible sidebar navigation component.

Fixes the Light-Mode transparent-background bug by using QFrame with
``WA_StyledBackground`` and a styled ``SidebarScroll`` viewport. Replaces
raw Unicode emoji glyphs with crisp theme-reactive SVG vector icons.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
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


class SidebarButton(QPushButton):
    """Individual vector-icon navigation button in the sidebar."""

    def __init__(self, item: NavItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.nav_item = item
        self.setObjectName("SidebarItem")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._active = False
        self._collapsed = False
        self._palette: ColorPalette = LIGHT_PALETTE

        self.setText(f"  {item.label}")
        self.setToolTip(item.label)
        self.setIconSize(QSize(CONTROLS.icon_md, CONTROLS.icon_md))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        if item.future:
            self.setEnabled(False)
            self.setToolTip(f"{item.label} — coming in a future release")

        self._refresh_visuals()

    @property
    def active(self) -> bool:
        return self._active

    @active.setter
    def active(self, value: bool) -> None:
        self._active = value
        self.setProperty("active", value)
        self._refresh_visuals()

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        self.setProperty("collapsed", collapsed)
        self.setText("" if collapsed else f"  {self.nav_item.label}")
        self.setToolTip(self.nav_item.label)
        self._refresh_visuals()

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._refresh_visuals()

    def _refresh_visuals(self) -> None:
        icon_color = (
            self._palette.sidebar_accent.hex()
            if self._active
            else self._palette.sidebar_icon.hex()
        )
        self.setIcon(svg_icon(self.nav_item.icon_name, icon_color, size=17))
        self.style().unpolish(self)
        self.style().polish(self)


class Sidebar(QFrame):
    """Grouped, collapsible primary navigation sidebar."""

    navigation_requested = Signal(str)
    collapsed_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._buttons: dict[str, SidebarButton] = {}
        self._section_labels: list[QLabel] = []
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

        # Brand Header (horizontal when expanded, stacked when collapsed)
        self._brand_box = QVBoxLayout()
        self._brand_box.setContentsMargins(0, 0, 0, SPACING.xs)
        self._brand_box.setSpacing(SPACING.xs)

        self._brand_row = QHBoxLayout()
        self._brand_row.setContentsMargins(SPACING.xs, 0, 0, 0)
        self._brand_row.setSpacing(SPACING.sm)

        self._brand_icon = QLabel()
        self._brand_icon.setFixedSize(28, 28)
        self._brand_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._brand_row.addWidget(self._brand_icon)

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

        self._brand_row.addWidget(self._brand_text_wrap, 1)

        self._collapse_btn = QPushButton()
        self._collapse_btn.setObjectName("SidebarCollapseBtn")
        self._collapse_btn.setToolTip("Collapse sidebar (Ctrl+B)")
        self._collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._collapse_btn.clicked.connect(self.toggle_collapsed)
        self._brand_row.addWidget(self._collapse_btn)

        self._brand_box.addLayout(self._brand_row)
        layout.addLayout(self._brand_box)

        # Navigation Scroll Area (styled explicitly so viewport matches sidebar_bg)
        scroll = QScrollArea()
        scroll.setObjectName("SidebarScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.viewport().setAutoFillBackground(False)

        nav_container = QWidget()
        nav_container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        nav_container.setStyleSheet("background: transparent;")
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, SPACING.xs, 0, SPACING.xs)
        nav_layout.setSpacing(2)

        for section in NAV_SECTIONS:
            items = [i for i in NAV_ITEMS if i.section == section]
            if not items:
                continue
            sec_lbl = QLabel(section)
            sec_lbl.setObjectName("SidebarSectionLabel")
            self._section_labels.append(sec_lbl)
            nav_layout.addWidget(sec_lbl)
            for item in items:
                btn = SidebarButton(item)
                btn.clicked.connect(lambda checked=False, k=item.key: self._on_nav_click(k))
                self._buttons[item.key] = btn
                nav_layout.addWidget(btn)

        nav_layout.addStretch()
        scroll.setWidget(nav_container)
        layout.addWidget(scroll, 1)

        # Footer: encryption status + version
        footer = QFrame()
        footer.setObjectName("SidebarFooter")
        footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(SPACING.sm, SPACING.sm, SPACING.sm, SPACING.xs)
        footer_layout.setSpacing(SPACING.xs)

        self._lock_icon = QLabel()
        self._lock_icon.setFixedSize(16, 16)
        self._lock_icon.setToolTip("Local data encrypted at rest (AES-256-GCM)")
        footer_layout.addWidget(self._lock_icon)

        self._footer_text = QLabel(f"AES-256 Encrypted · v{__version__}")
        self._footer_text.setObjectName("SidebarFooterText")
        footer_layout.addWidget(self._footer_text, 1)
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
        for btn in self._buttons.values():
            btn.set_collapsed(collapsed)
        self._collapse_btn.setToolTip(
            "Expand sidebar (Ctrl+B)" if collapsed else "Collapse sidebar (Ctrl+B)"
        )
        # Re-parent collapse button so icon + chevron stay centered when collapsed.
        self._brand_row.removeWidget(self._collapse_btn)
        self._brand_box.removeWidget(self._collapse_btn)
        if collapsed:
            self._brand_row.setContentsMargins(0, 0, 0, 0)
            self._brand_row.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            self._brand_box.addWidget(self._collapse_btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        else:
            self._brand_row.setContentsMargins(SPACING.xs, 0, 0, 0)
            self._brand_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
            self._brand_row.addWidget(self._collapse_btn)
        self._refresh_icons()
        self.collapsed_changed.emit(collapsed)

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
