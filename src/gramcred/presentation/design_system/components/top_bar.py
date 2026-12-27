"""GramCred top header bar component.

Provides clean breadcrumbs, real sync/mode indicator, accessible theme toggle,
and a native Qt user/account menu (Settings, About GramCred, Exit GramCred).
Preserves ``search_requested`` as a future hook without exposing a fake search
control (SH-02).
"""

from __future__ import annotations

from typing import override

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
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


class _UserMenuButton(QPushButton):
    """Push button whose size hint tracks its embedded avatar/name/chevron layout."""

    @override
    def sizeHint(self) -> QSize:
        lay = self.layout()
        return lay.sizeHint() if lay is not None else super().sizeHint()

    @override
    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()


class TopBar(QFrame):
    """Application top header bar with breadcrumb, status, theme toggle, and account menu."""

    theme_toggle_requested = Signal()
    search_requested = Signal()  # Preserved future hook (SH-02); no visible fake trigger.
    settings_requested = Signal()
    about_requested = Signal()
    exit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setAccessibleName("Top header bar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(CONTROLS.topbar_height)
        self._palette: ColorPalette = LIGHT_PALETTE
        self._is_dark = False
        self._is_online = False
        self._display_name = "Local Workspace"
        self._role_label = "Not signed in"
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
        self._crumb_sep.setAccessibleName("")
        layout.addWidget(self._crumb_sep)

        self._context_label = QLabel("Dashboard")
        self._context_label.setObjectName("BreadcrumbCurrent")
        self._context_label.setAccessibleName("Current page")
        layout.addWidget(self._context_label)

        layout.addStretch()

        # Sync / Mode Status Pill
        self._sync_badge = StatusBadge("Offline", tone="neutral")
        self._sync_badge.setToolTip("Sync status — local offline-first mode")
        self._sync_badge.setAccessibleName("Sync status: Offline")
        layout.addWidget(self._sync_badge)

        # Theme Toggle (crisp 34x34 SVG icon button — zero clipping)
        self._theme_btn = QPushButton()
        self._theme_btn.setObjectName("TopBarIconBtn")
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._theme_btn.setIconSize(QSize(16, 16))
        self._theme_btn.clicked.connect(self.theme_toggle_requested.emit)
        self._update_theme_btn_a11y()
        layout.addWidget(self._theme_btn)

        # Interactive User Account Menu Button
        self._user_btn = _UserMenuButton()
        self._user_btn.setObjectName("TopBarUserBtn")
        self._user_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._user_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._user_btn.setFixedHeight(38)
        self._user_btn.clicked.connect(self._open_user_menu)

        chip_layout = QHBoxLayout(self._user_btn)
        chip_layout.setContentsMargins(6, 4, 10, 4)
        chip_layout.setSpacing(SPACING.sm)

        self._avatar = QLabel("GC")
        self._avatar.setObjectName("UserAvatar")
        self._avatar.setFixedSize(24, 24)
        self._avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chip_layout.addWidget(self._avatar)

        user_col = QVBoxLayout()
        user_col.setContentsMargins(0, 0, 0, 0)
        user_col.setSpacing(0)
        self._user_name = QLabel(self._display_name)
        self._user_name.setObjectName("UserNameLabel")
        user_col.addWidget(self._user_name)
        self._user_role = QLabel(self._role_label)
        self._user_role.setObjectName("UserRoleLabel")
        user_col.addWidget(self._user_role)
        chip_layout.addLayout(user_col)

        self._user_chevron = QLabel()
        self._user_chevron.setFixedSize(14, 14)
        self._user_chevron.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chip_layout.addWidget(self._user_chevron)

        # Native Qt Account Menu (approved actions only: Settings, About, Exit).
        self._user_menu = QMenu(self)
        self._user_menu.setAccessibleName("Account menu")

        self._menu_identity_action = QAction(self._user_menu)
        self._menu_identity_action.setEnabled(False)
        self._user_menu.addAction(self._menu_identity_action)

        self._user_menu.addSeparator()

        self._settings_action = QAction("&Settings", self._user_menu)
        self._settings_action.setToolTip("Open application settings")
        self._settings_action.triggered.connect(self.settings_requested.emit)
        self._user_menu.addAction(self._settings_action)

        self._about_action = QAction("&About GramCred", self._user_menu)
        self._about_action.setToolTip("View GramCred version and storage information")
        self._about_action.triggered.connect(self.about_requested.emit)
        self._user_menu.addAction(self._about_action)

        self._user_menu.addSeparator()

        self._exit_action = QAction("E&xit GramCred", self._user_menu)
        self._exit_action.setToolTip("Save encrypted database and close GramCred")
        self._exit_action.triggered.connect(self.exit_requested.emit)
        self._user_menu.addAction(self._exit_action)

        self._update_user_a11y()
        layout.addWidget(self._user_btn)

    @property
    def user_menu(self) -> QMenu:
        """Return the native account menu instance."""
        return self._user_menu

    def _open_user_menu(self) -> None:
        menu_hint = self._user_menu.sizeHint()
        x = self._user_btn.width() - menu_hint.width()
        pos = self._user_btn.mapToGlobal(QPoint(x, self._user_btn.height() + 4))
        self._user_menu.exec(pos)

    def _update_theme_btn_a11y(self) -> None:
        target = "light" if self._is_dark else "dark"
        self._theme_btn.setAccessibleName(f"Switch to {target} theme")
        self._theme_btn.setAccessibleDescription(f"Toggle color theme to {target} mode (Ctrl+Shift+T)")
        self._theme_btn.setToolTip(f"Switch to {target} theme (Ctrl+Shift+T)")

    def _update_user_a11y(self) -> None:
        summary = f"{self._display_name} · {self._role_label}"
        self._menu_identity_action.setText(summary)
        self._user_btn.setAccessibleName(f"Account menu: {self._display_name}")
        self._user_btn.setAccessibleDescription(
            f"{summary}. Press Enter or Space to open account menu."
        )
        self._user_btn.setToolTip(summary)

    def set_context(self, text: str) -> None:
        self._context_label.setText(text)
        self._context_label.setAccessibleDescription(f"Current page is {text}")

    def set_user(self, display_name: str, role_label: str) -> None:
        clean_name = display_name.strip() or "User"
        clean_role = humanize_label(role_label)
        self._display_name = clean_name
        self._role_label = clean_role
        self._avatar.setText(user_initials(clean_name))
        self._user_name.setText(clean_name)
        self._user_role.setText(clean_role)
        self._update_user_a11y()

    def set_sync_status(self, status: str, is_online: bool = False) -> None:
        self._is_online = is_online
        self._sync_badge.set_tone("success" if is_online else "neutral", status)
        self._sync_badge.setToolTip(f"Sync status — {status.lower()}")
        self._sync_badge.setAccessibleName(f"Sync status: {status}")

    def set_theme_icon(self, is_dark: bool) -> None:
        self._is_dark = is_dark
        self._update_theme_btn_a11y()
        self._refresh_icons()

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._refresh_icons()

    def _refresh_icons(self) -> None:
        p = self._palette
        self._crumb_sep.setPixmap(
            render_icon_pixmap("chevron_right", p.text_tertiary.hex(), size=12)
        )
        icon_name = "sun" if self._is_dark else "moon"
        self._theme_btn.setIcon(svg_icon(icon_name, p.text_primary.hex(), size=16))
        self._user_chevron.setPixmap(
            render_icon_pixmap("chevron_down", p.text_tertiary.hex(), size=12)
        )
        self._settings_action.setIcon(svg_icon("settings", p.text_secondary.hex(), size=15))
        self._about_action.setIcon(svg_icon("info", p.text_secondary.hex(), size=15))
        self._exit_action.setIcon(svg_icon("log_out", p.text_secondary.hex(), size=15))
