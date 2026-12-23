"""Settings page: theme preferences, encryption key status, and key rotation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.design_system.tokens import SPACING
from gramcred.presentation.pages.auth_dialogs import RecoveryKeyDialog

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class SettingsPage(QWidget):
    """Application appearance and encryption key-management settings."""

    def __init__(self, theme: ThemeEngine, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._setup_ui()

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        self._services = services
        self._actor = actor
        self.refresh()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        header = PageHeader(
            title="Settings",
            subtitle="Appearance preferences and local encryption key status",
        )
        layout.addWidget(header)

        # Appearance card
        appearance_card = QFrame()
        appearance_card.setObjectName("MetricCard")
        app_form = QFormLayout(appearance_card)
        self._theme_combo = QComboBox()
        self._theme_combo.addItem("System Default", ThemeMode.SYSTEM)
        self._theme_combo.addItem("Light", ThemeMode.LIGHT)
        self._theme_combo.addItem("Dark", ThemeMode.DARK)
        idx = self._theme_combo.findData(self._theme.mode)
        if idx >= 0:
            self._theme_combo.setCurrentIndex(idx)
        self._theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        app_form.addRow("Theme Mode", self._theme_combo)
        layout.addWidget(appearance_card)

        # Encryption & key status card
        sec_card = QFrame()
        sec_card.setObjectName("MetricCard")
        sec_form = QFormLayout(sec_card)
        self._key_status_label = QLabel("Plaintext / unbound")
        self._key_status_label.setObjectName("SecondaryLabel")
        sec_form.addRow("Active Key ID", self._key_status_label)

        self._retained_label = QLabel("-")
        self._retained_label.setObjectName("SecondaryLabel")
        sec_form.addRow("Retained Key Versions", self._retained_label)

        self._rotate_btn = QPushButton("Rotate Encryption Key")
        self._rotate_btn.setObjectName("SecondaryButton")
        self._rotate_btn.clicked.connect(self._rotate_key)
        sec_form.addRow("Key Rotation", self._rotate_btn)
        layout.addWidget(sec_card)

        note = QLabel(
            "Note: Changing your login password does not affect your encryption keys. "
            "Always keep a printed copy of your latest Recovery Key offline."
        )
        note.setObjectName("SecondaryLabel")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch()

    def refresh(self) -> None:
        if self._services is None or self._services.key_manager is None:
            self._key_status_label.setText("Not configured")
            self._retained_label.setText("0")
            self._rotate_btn.setEnabled(False)
            return

        km = self._services.key_manager
        if not km.is_initialized:
            self._key_status_label.setText("Uninitialized")
            self._retained_label.setText("0")
            self._rotate_btn.setEnabled(False)
            return

        self._key_status_label.setText(km.active_key_id)
        self._retained_label.setText(str(len(km.list_key_ids())))
        self._rotate_btn.setEnabled(True)

    def _on_theme_changed(self) -> None:
        mode = self._theme_combo.currentData()
        if isinstance(mode, ThemeMode):
            self._theme.set_mode(mode)

    def _rotate_key(self) -> None:
        if self._services is None or self._services.key_manager is None:
            return
        try:
            res = self._services.key_manager.rotate_root_key()
            dlg = RecoveryKeyDialog(res.recovery_key, parent=self)
            dlg.exec()
            self.refresh()
            QMessageBox.information(
                self,
                "Key Rotated",
                f"Active encryption key rotated to:\n{res.new_key_id}\n\n"
                "Historical keys are retained so older backups and documents stay readable.",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Key Rotation Error", str(exc))
