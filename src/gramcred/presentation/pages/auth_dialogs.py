"""Authentication and first-run Recovery Key confirmation dialogs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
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
from gramcred.presentation.design_system.tokens import SPACING, TYPOGRAPHY

if TYPE_CHECKING:
    from gramcred.application.auth_service import AuthService


class RecoveryKeyDialog(QDialog):
    """Displays a newly generated 256-bit Recovery Key once with explicit acknowledgement."""

    def __init__(self, recovery_key: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("GramCred — Save Your Recovery Key")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.lg, SPACING.lg, SPACING.lg, SPACING.lg)
        layout.setSpacing(SPACING.md)

        title = QLabel("Save Your Encryption Recovery Key")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        warning = QLabel(
            "Store this recovery key offline in a safe place. If you lose both access "
            "to this Windows user profile and this recovery key, your encrypted "
            "database, backups, and documents cannot be recovered."
        )
        warning.setObjectName("SecondaryLabel")
        warning.setWordWrap(True)
        layout.addWidget(warning)

        key_display = QLineEdit(recovery_key)
        key_display.setReadOnly(True)
        key_display.setAlignment(Qt.AlignmentFlag.AlignCenter)
        key_display.setStyleSheet(
            f"font-family: {TYPOGRAPHY.family_mono}; font-size: {TYPOGRAPHY.size_md}px;"
        )
        layout.addWidget(key_display)

        self._ack_checkbox = QCheckBox(
            "I have saved this recovery key in a secure location."
        )
        self._ack_checkbox.toggled.connect(self._on_ack_toggled)
        layout.addWidget(self._ack_checkbox)

        row = QHBoxLayout()
        row.addStretch()
        self._confirm_btn = QPushButton("Continue")
        self._confirm_btn.setObjectName("PrimaryButton")
        self._confirm_btn.setEnabled(False)
        self._confirm_btn.clicked.connect(self.accept)
        row.addWidget(self._confirm_btn)
        layout.addLayout(row)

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
    ) -> None:
        super().__init__(parent)
        self._auth = auth_service
        self._device_id = device_id
        self._bootstrap_mode = bootstrap_mode
        self.authenticated_context: AuthenticatedContext | None = None

        self.setWindowTitle(
            "GramCred — Create Owner Account" if bootstrap_mode else "GramCred — Sign In"
        )
        self.setMinimumWidth(420)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.lg, SPACING.lg, SPACING.lg, SPACING.lg)
        layout.setSpacing(SPACING.md)

        heading = QLabel(
            "Create Primary Owner Account" if self._bootstrap_mode else "Sign In to GramCred"
        )
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)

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

        self._password_edit = QLineEdit()
        self._password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._password_edit.setPlaceholderText(
            "Minimum 10 characters" if self._bootstrap_mode else "Password"
        )
        form.addRow("Password", self._password_edit)

        self._mfa_edit: QLineEdit | None = None
        if not self._bootstrap_mode:
            self._mfa_edit = QLineEdit()
            self._mfa_edit.setPlaceholderText("Optional (if MFA enabled)")
            form.addRow("MFA Code", self._mfa_edit)

        layout.addLayout(form)

        self._error_label = QLabel("")
        self._error_label.setObjectName("RiskHigh")
        self._error_label.setWordWrap(True)
        layout.addWidget(self._error_label)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        submit_btn = QPushButton("Create Account" if self._bootstrap_mode else "Sign In")
        submit_btn.setObjectName("PrimaryButton")
        submit_btn.clicked.connect(self._submit)
        buttons.addWidget(submit_btn)
        layout.addLayout(buttons)

    def _submit(self) -> None:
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
        except (ValueError, AuthError) as exc:
            self._error_label.setText(str(exc))
