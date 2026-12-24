"""GramCred top header bar component.

Fixes button clipping by using dedicated object names (``TopBarSearchBtn``,
``TopBarIconBtn``) with properly sized geometry, adds clean breadcrumbs,
workspace/encryption badge, and authenticated user profile chip.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gramcred.presentation.design_system.components.widgets import StatusBadge
from gramcred.presentation.design_system.formatters import humanize_label, user_initials
from gramcred.presentation.design_system.icons import render_icon_pixmap, svg_icon
from gramcred.presentation.design_system.tokens import (
    CONTROLS,
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)


class TopBar(QFrame):
    """Application top header bar with breadcrumb, actions, status, and user chip."""

    theme_toggle_requested = Signal()
    search_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(CONTROLS.topbar_height)
        self._palette: ColorPalette = LIGHT_PALETTE
        self._is_dark = False
        self._is_online = False
        self._setup_ui()
        self.apply_theme(self._palette)

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, 0, SPACING.lg, 0)
        layout.setSpacing(SPACING.md)

        # Breadcrumb: GramCred > Page
        crumb_root = QLabel("GramCred")
        crumb_root.setObjectName("BreadcrumbRoot")
        layout.addWidget(crumb_root)

        self._crumb_sep = QLabel()
        self._crumb_sep.setFixedSize(14, 14)
        self._crumb_sep.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._crumb_sep)

        self._context_label = QLabel("Dashboard")
        self._context_label.setObjectName("BreadcrumbCurrent")
        layout.addWidget(self._context_label)

        layout.addStretch()

        # Compact Search Trigger (Ctrl+K)
        self._search_btn = QPushButton("  Search…   Ctrl+K")
        self._search_btn.setObjectName("TopBarSearchBtn")
        self._search_btn.setToolTip("Global Search (Ctrl+K)")
        self._search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._search_btn.setIconSize(QSize(14, 14))
        self._search_btn.clicked.connect(self.search_requested.emit)
        layout.addWidget(self._search_btn)

        # Sync / Mode Status Pill
        self._sync_badge = StatusBadge("Offline", tone="neutral")
        self._sync_badge.setToolTip("Sync status — local offline-first mode")
        layout.addWidget(self._sync_badge)

        # Theme Toggle (crisp 34x34 SVG icon button — zero clipping)
        self._theme_btn = QPushButton()
        self._theme_btn.setObjectName("TopBarIconBtn")
        self._theme_btn.setToolTip("Toggle dark / light theme (Ctrl+Shift+T)")
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.setIconSize(QSize(16, 16))
        self._theme_btn.clicked.connect(self.theme_toggle_requested.emit)
        layout.addWidget(self._theme_btn)

        # User Profile Chip
        self._user_chip = QFrame()
        self._user_chip.setObjectName("TopBarUserChip")
        self._user_chip.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._user_chip.setFixedHeight(38)
        chip_layout = QHBoxLayout(self._user_chip)
        chip_layout.setContentsMargins(6, 4, 12, 4)
        chip_layout.setSpacing(SPACING.sm)

        self._avatar = QLabel("GC")
        self._avatar.setObjectName("UserAvatar")
        self._avatar.setFixedSize(24, 24)
        self._avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chip_layout.addWidget(self._avatar)

        user_col = QVBoxLayout()
        user_col.setContentsMargins(0, 0, 0, 0)
        user_col.setSpacing(0)
        self._user_name = QLabel("Local Workspace")
        self._user_name.setObjectName("UserNameLabel")
        user_col.addWidget(self._user_name)
        self._user_role = QLabel("Not signed in")
        self._user_role.setObjectName("UserRoleLabel")
        user_col.addWidget(self._user_role)
        chip_layout.addLayout(user_col)

        layout.addWidget(self._user_chip)

    def set_context(self, text: str) -> None:
        self._context_label.setText(text)

    def set_user(self, display_name: str, role_label: str) -> None:
        clean_name = display_name.strip() or "User"
        self._avatar.setText(user_initials(clean_name))
        self._user_name.setText(clean_name)
        self._user_role.setText(humanize_label(role_label))

    def set_sync_status(self, status: str, is_online: bool = False) -> None:
        self._is_online = is_online
        self._sync_badge.set_tone("success" if is_online else "neutral", status)
        self._sync_badge.setToolTip(f"Sync status — {status.lower()}")

    def set_theme_icon(self, is_dark: bool) -> None:
        self._is_dark = is_dark
        self._refresh_icons()

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._refresh_icons()

    def _refresh_icons(self) -> None:
        p = self._palette
        self._crumb_sep.setPixmap(
            render_icon_pixmap("chevron_right", p.text_tertiary.hex(), size=12)
        )
        self._search_btn.setIcon(svg_icon("search", p.text_tertiary.hex(), size=14))
        icon_name = "sun" if self._is_dark else "moon"
        self._theme_btn.setIcon(svg_icon(icon_name, p.text_primary.hex(), size=16))
