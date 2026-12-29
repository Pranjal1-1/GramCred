"""Authentication and first-run Recovery Key confirmation dialogs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gramcred.domain.entities.identity import (
    AccountThrottledError,
    AuthenticatedContext,
    AuthError,
    Role,
)
from gramcred.presentation.design_system.components.widgets import Banner, StatusBadge
from gramcred.presentation.design_system.icons import render_icon_pixmap, svg_icon
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    TYPOGRAPHY,
    ColorPalette,
)

if TYPE_CHECKING:
    from gramcred.application.auth_service import AuthService


class RecoveryKeyDialog(QDialog):
    """Displays a newly generated 256-bit Recovery Key once with copy & acknowledgement."""

    def __init__(
        self,
        recovery_key: str,
        parent: QWidget | None = None,
        *,
        palette: ColorPalette | None = None,
    ) -> None:
        super().__init__(parent)
        self._recovery_key = recovery_key
        self._palette: ColorPalette = palette or LIGHT_PALETTE
        self.setWindowTitle("GramCred — Save Your Recovery Key")
        self.setMinimumWidth(540)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.xl, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(SPACING.sm)
        self._icon_label = QLabel()
        brand_row.addWidget(self._icon_label)
        title = QLabel("Save Your Encryption Recovery Key")
        title.setObjectName("PageTitle")
        brand_row.addWidget(title, 1)
        layout.addLayout(brand_row)

        self._warning_banner = Banner(
            "Store this key offline in a safe place. If you lose both this Windows user "
            "profile and this recovery key, your encrypted database, backups, and documents "
            "cannot be recovered.",
            tone="warning",
        )
        layout.addWidget(self._warning_banner)

        key_row = QHBoxLayout()
        key_row.setSpacing(SPACING.sm)
        key_display = QLineEdit(recovery_key)
        key_display.setReadOnly(True)
        key_display.setAlignment(Qt.AlignmentFlag.AlignCenter)
        key_display.setStyleSheet(
            f"font-family: {TYPOGRAPHY.family_mono}; font-size: {TYPOGRAPHY.size_md}px; "
            f"font-weight: {TYPOGRAPHY.weight_semibold}; padding: 10px;"
        )
        key_row.addWidget(key_display, 1)

        self._copy_btn = QPushButton("Copy")
        self._copy_btn.setObjectName("SecondaryButton")
        self._copy_btn.setIconSize(QSize(15, 15))
        self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_btn.clicked.connect(self._copy_key)
        key_row.addWidget(self._copy_btn)
        layout.addLayout(key_row)

        self._ack_checkbox = QCheckBox(
            "I have saved this recovery key in a secure offline location."
        )
        self._ack_checkbox.toggled.connect(self._on_ack_toggled)
        layout.addWidget(self._ack_checkbox)

        row = QHBoxLayout()
        row.addStretch()
        self._confirm_btn = QPushButton("Continue")
        self._confirm_btn.setObjectName("PrimaryButton")
        self._confirm_btn.setEnabled(False)
        self._confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm_btn.clicked.connect(self.accept)
        row.addWidget(self._confirm_btn)
        layout.addLayout(row)

        self.apply_theme(self._palette)

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._icon_label.setPixmap(render_icon_pixmap("key", palette.primary.hex(), size=22))
        self._copy_btn.setIcon(svg_icon("copy", palette.text_primary.hex(), size=15))
        self._warning_banner.apply_theme(palette)

    def _copy_key(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._recovery_key)
            self._copy_btn.setText("Copied")

    def _on_ack_toggled(self, checked: bool) -> None:
        self._confirm_btn.setEnabled(checked)


class LoginDialog(QDialog):
    """Local sign-in and first-run Owner bootstrap dialog."""

    def __init__(
        self,
        auth_service: AuthService,
        device_id: str,
        *,
        bootstrap_mode: bool = False,
        parent: QWidget | None = None,
        palette: ColorPalette | None = None,
    ) -> None:
        super().__init__(parent)
        self._auth = auth_service
        self._device_id = device_id
        self._bootstrap_mode = bootstrap_mode
        self._palette: ColorPalette = palette or LIGHT_PALETTE
        self.authenticated_context: AuthenticatedContext | None = None

        self.setWindowTitle(
            "GramCred — Create Owner Account" if bootstrap_mode else "GramCred — Sign In"
        )
        self.setMinimumWidth(440)
        self._build_ui()
        self.apply_theme(self._palette)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.xl, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        # Brand header
        brand_row = QHBoxLayout()
        brand_row.setSpacing(SPACING.sm)
        self._logo_label = QLabel()
        brand_row.addWidget(self._logo_label)

        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        heading = QLabel(
            "Create Owner Account" if self._bootstrap_mode else "Sign In to GramCred"
        )
        heading.setObjectName("PageTitle")
        title_col.addWidget(heading)
        sub = QLabel(
            "Set up primary administrator credentials for this encrypted workspace."
            if self._bootstrap_mode
            else "Access your encrypted local financial intelligence workspace."
        )
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        title_col.addWidget(sub)
        brand_row.addLayout(title_col, 1)
        layout.addLayout(brand_row)

        badge_row = QHBoxLayout()
        self._vault_badge = StatusBadge("AES-256 Encrypted Vault", tone="success")
        badge_row.addWidget(self._vault_badge)
        badge_row.addStretch()
        layout.addLayout(badge_row)

        form = QFormLayout()
        form.setSpacing(SPACING.sm)

        self._username_edit = QLineEdit()
        self._username_edit.setPlaceholderText("Username")
        form.addRow("Username", self._username_edit)

        self._display_name_edit: QLineEdit | None = None
        if self._bootstrap_mode:
            self._display_name_edit = QLineEdit()
            self._display_name_edit.setPlaceholderText("Full name")
            form.addRow("Display Name", self._display_name_edit)

        pw_row = QHBoxLayout()
        pw_row.setSpacing(SPACING.xs)
        self._password_edit = QLineEdit()
        self._password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._password_edit.setPlaceholderText(
            "Minimum 10 characters" if self._bootstrap_mode else "Password"
        )
        pw_row.addWidget(self._password_edit, 1)

        self._pw_toggle = QPushButton()
        self._pw_toggle.setObjectName("TopBarIconBtn")
        self._pw_toggle.setToolTip("Show / hide password")
        self._pw_toggle.setCheckable(True)
        self._pw_toggle.setIconSize(QSize(15, 15))
        self._pw_toggle.toggled.connect(self._toggle_password)
        pw_row.addWidget(self._pw_toggle)
        form.addRow("Password", pw_row)

        self._mfa_edit: QLineEdit | None = None
        if not self._bootstrap_mode:
            self._mfa_edit = QLineEdit()
            self._mfa_edit.setPlaceholderText("Optional (if MFA enabled)")
            form.addRow("MFA Code", self._mfa_edit)

        layout.addLayout(form)

        self._error_label = QLabel("")
        self._error_label.setObjectName("RiskHigh")
        self._error_label.setWordWrap(True)
        self._error_label.hide()
        layout.addWidget(self._error_label)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        submit_btn = QPushButton("Create Account" if self._bootstrap_mode else "Sign In")
        submit_btn.setObjectName("PrimaryButton")
        submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        submit_btn.clicked.connect(self._submit)
        buttons.addWidget(submit_btn)
        layout.addLayout(buttons)

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._logo_label.setPixmap(render_icon_pixmap("brand", palette.primary.hex(), size=28))
        self._vault_badge.apply_theme(palette)
        icon_name = "eye_off" if self._pw_toggle.isChecked() else "eye"
        self._pw_toggle.setIcon(svg_icon(icon_name, palette.text_secondary.hex(), size=15))

    def _toggle_password(self, shown: bool) -> None:
        self._password_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if shown else QLineEdit.EchoMode.Password
        )
        icon_name = "eye_off" if shown else "eye"
        self._pw_toggle.setIcon(svg_icon(icon_name, self._palette.text_secondary.hex(), size=15))

    def _submit(self) -> None:
        self._error_label.hide()
        username = self._username_edit.text().strip()
        password = self._password_edit.text()
        try:
            if self._bootstrap_mode:
                display = (
                    self._display_name_edit.text().strip()
                    if self._display_name_edit is not None
                    else username
                )
                self._auth.create_user(
                    username=username,
                    display_name=display or username,
                    password=password,
                    roles=frozenset({Role.OWNER}),
                )
            mfa_code = (
                self._mfa_edit.text().strip() or None
                if self._mfa_edit is not None
                else None
            )
            result = self._auth.authenticate(
                username=username,
                password=password,
                device_id=self._device_id,
                mfa_code=mfa_code,
            )
            self.authenticated_context = result.context
            self.accept()
        except AccountThrottledError as exc:
            self._error_label.setText(str(exc))
            self._error_label.show()
        except (ValueError, AuthError) as exc:
            self._error_label.setText(str(exc))
            self._error_label.show()
