"""Settings page — Calm Precision Fintech redesign.

Organizes genuinely implemented preferences into bounded, scannable cards:
Appearance, Security & Encryption, Backup & Recovery (with confirmation-gated
key rotation), AI Assistant & Privacy status, and About GramCred.
"""

from __future__ import annotations

import contextlib
import platform
import sys
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gramcred import __app_name__, __version__
from gramcred.domain.entities.ai import AiProviderStatus
from gramcred.infrastructure.config import save_theme_preference
from gramcred.infrastructure.database.engine import get_schema_version
from gramcred.infrastructure.database.migrations import LATEST_SCHEMA_VERSION
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    SectionCard,
    StatusBadge,
)
from gramcred.presentation.design_system.icons import svg_icon
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.design_system.tokens import (
    SPACING,
    TYPOGRAPHY,
    ColorPalette,
)
from gramcred.presentation.pages.auth_dialogs import RecoveryKeyDialog

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class _ElidedPathLabel(QLabel):
    """Single-line middle-elided path label that never collapses QFormLayout.

    ``text()`` always returns the full un-elided path for tests, clipboard copy,
    and programmatic inspection, while ``paintEvent`` middle-elides the visible
    rendering to fit the current width with zero clipping or awkward wrapping.
    """

    def __init__(self, text: str = "-", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("MonoLabel")
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Backup directory")
        self._sync_metadata(text)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt override)
        super().setText(text)
        self._sync_metadata(text)
        self.updateGeometry()
        self.update()

    def _sync_metadata(self, text: str) -> None:
        has_path = bool(text) and text != "-"
        self.setToolTip(text if has_path else "")
        self.setAccessibleDescription(text if has_path else "No backup directory configured")

    def elided_text(self) -> str:
        """Return the middle-elided string computed for the current widget width."""
        available = max(0, self.contentsRect().width())
        if available <= 0:
            return self.text()
        return self.fontMetrics().elidedText(
            self.text(),
            Qt.TextElideMode.ElideMiddle,
            available,
        )

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt override)
        return QSize(0, self.fontMetrics().height() + 4)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt override)
        fm = self.fontMetrics()
        preferred_w = min(fm.horizontalAdvance(self.text()), 480)
        return QSize(preferred_w, fm.height() + 4)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt override)
        del event
        painter = QPainter(self)
        try:
            painter.setFont(self.font())
            painter.setPen(self.palette().color(self.foregroundRole()))
            rect = self.contentsRect()
            shown = self.fontMetrics().elidedText(
                self.text(),
                Qt.TextElideMode.ElideMiddle,
                max(0, rect.width()),
            )
            painter.drawText(
                rect,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                shown,
            )
        finally:
            painter.end()


class SettingsPage(QWidget):
    """Application appearance, security, backup/recovery, AI privacy, and app info."""

    def __init__(self, theme: ThemeEngine, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._palette: ColorPalette = theme.palette
        self._setup_ui()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Sync theme indicator badges and banners after a theme change."""
        self._palette = palette
        self._sync_theme_controls()
        self._credentials_banner.apply_theme(palette)
        self._rotation_banner.apply_theme(palette)
        self._ai_privacy_banner.apply_theme(palette)
        self._copy_backup_dir_btn.setIcon(svg_icon("copy", palette.text_primary.hex(), size=14))
        self._backup_dir_label.update()

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        self._services = services
        self._actor = actor
        self.refresh()

    def _setup_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        canvas = QWidget()
        canvas_layout = QVBoxLayout(canvas)
        canvas_layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.xl)
        canvas_layout.setSpacing(SPACING.md)

        container = QWidget()
        container.setMaximumWidth(860)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING.md)

        header = PageHeader(
            title="Settings",
            subtitle="Appearance, encryption key management, backup policy, AI privacy, and application details",
        )
        layout.addWidget(header)

        # 1. Appearance
        appearance_card = SectionCard(
            "Appearance",
            "Switch between Light, Dark, or Windows system theme immediately",
        )
        self._active_theme_badge = StatusBadge("Light Mode", tone="info")
        appearance_card.add_header_widget(self._active_theme_badge)

        app_form = QFormLayout()
        app_form.setSpacing(SPACING.sm)
        self._theme_combo = QComboBox()
        self._theme_combo.setObjectName("SettingsThemeCombo")
        self._theme_combo.setMaximumWidth(260)
        self._theme_combo.addItem("System Default", ThemeMode.SYSTEM.value)
        self._theme_combo.addItem("Light", ThemeMode.LIGHT.value)
        self._theme_combo.addItem("Dark", ThemeMode.DARK.value)
        self._theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        app_form.addRow("Theme Mode", self._theme_combo)
        appearance_card.body_layout.addLayout(app_form)

        theme_note = QLabel(
            "Theme changes apply immediately across every screen and persist across restarts."
        )
        theme_note.setObjectName("MutedLabel")
        theme_note.setStyleSheet(f"font-size: {TYPOGRAPHY.size_xs}px;")
        appearance_card.body_layout.addWidget(theme_note)
        layout.addWidget(appearance_card)

        # 2. Security & Encryption
        sec_card = SectionCard(
            "Security & Encryption",
            "Local AES-256-GCM database vault and OS-protected key hierarchy (no secrets displayed)",
        )
        self._vault_badge = StatusBadge("AES-256-GCM", tone="success")
        sec_card.add_header_widget(self._vault_badge)

        sec_form = QFormLayout()
        sec_form.setSpacing(SPACING.sm)
        self._key_status_label = QLabel("Plaintext / unbound")
        self._key_status_label.setObjectName("MonoLabel")
        self._key_status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        sec_form.addRow("Active Key ID", self._key_status_label)

        self._retained_label = QLabel("-")
        self._retained_label.setObjectName("SecondaryLabel")
        sec_form.addRow("Retained Key Versions", self._retained_label)

        self._key_protection_label = QLabel(
            "Windows DPAPI + offline Recovery Key"
            if sys.platform == "win32"
            else "Platform secret store + offline Recovery Key"
        )
        self._key_protection_label.setObjectName("SecondaryLabel")
        sec_form.addRow("Key Protection", self._key_protection_label)
        sec_card.body_layout.addLayout(sec_form)

        self._credentials_banner = Banner(
            "Login Password authenticates your account (changeable without re-encrypting data). "
            "Recovery Key unwraps your keyring offline if Windows resets. "
            "Encryption Root Key stays outside the database to encrypt your vault, backups, and documents.",
            tone="info",
        )
        self._credentials_banner.setMinimumHeight(64)
        sec_card.body_layout.addWidget(self._credentials_banner)
        layout.addWidget(sec_card)

        # 3. Backup & Recovery
        bkp_card = SectionCard(
            "Backup & Recovery",
            "Manage encrypted backup location and encryption root key rotation",
        )
        bkp_form = QFormLayout()
        bkp_form.setSpacing(SPACING.sm)
        bkp_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        path_row = QHBoxLayout()
        path_row.setContentsMargins(0, 0, 0, 0)
        path_row.setSpacing(SPACING.sm)
        self._backup_dir_label = _ElidedPathLabel("-")
        path_row.addWidget(self._backup_dir_label, 1)

        self._copy_backup_dir_btn = QPushButton("Copy")
        self._copy_backup_dir_btn.setObjectName("SecondaryButton")
        self._copy_backup_dir_btn.setIcon(svg_icon("copy", self._palette.text_primary.hex(), size=14))
        self._copy_backup_dir_btn.setIconSize(QSize(14, 14))
        self._copy_backup_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_backup_dir_btn.setAccessibleName("Copy backup directory path")
        self._copy_backup_dir_btn.setToolTip("Copy full backup directory path to clipboard")
        self._copy_backup_dir_btn.setEnabled(False)
        self._copy_backup_dir_btn.clicked.connect(self._copy_backup_dir)
        path_row.addWidget(self._copy_backup_dir_btn, 0)
        bkp_form.addRow("Backup Directory", path_row)
        bkp_card.body_layout.addLayout(bkp_form)

        bkp_hint = QLabel(
            "To create and verify encrypted local backups, open Administration -> Backups."
        )
        bkp_hint.setObjectName("MutedLabel")
        bkp_hint.setWordWrap(True)
        bkp_hint.setStyleSheet(f"font-size: {TYPOGRAPHY.size_xs}px;")
        bkp_card.body_layout.addWidget(bkp_hint)

        self._rotation_banner = Banner(
            "Rotating the encryption key generates a new Root Key and a new Recovery Key. "
            "Historical keys are retained so older backups and documents stay readable. "
            "Store the new Recovery Key offline immediately.",
            tone="warning",
        )
        self._rotation_banner.setMinimumHeight(56)
        bkp_card.body_layout.addWidget(self._rotation_banner)

        rotate_row = QHBoxLayout()
        self._rotate_btn = QPushButton("Rotate Encryption Key")
        self._rotate_btn.setObjectName("SecondaryButton")
        self._rotate_btn.setMaximumWidth(220)
        self._rotate_btn.clicked.connect(self._rotate_key)
        rotate_row.addWidget(self._rotate_btn)
        rotate_row.addStretch()
        bkp_card.body_layout.addLayout(rotate_row)
        layout.addWidget(bkp_card)

        # 4. AI Assistant & Privacy
        ai_card = SectionCard(
            "AI Assistant & Privacy",
            "Read-only status of the active AI provider and data-egress policy",
        )
        self._ai_status_badge = StatusBadge("Offline Ready", tone="success")
        ai_card.add_header_widget(self._ai_status_badge)

        ai_form = QFormLayout()
        ai_form.setSpacing(SPACING.sm)
        self._ai_provider_label = QLabel("-")
        self._ai_provider_label.setObjectName("SecondaryLabel")
        ai_form.addRow("Active Provider", self._ai_provider_label)
        self._ai_policy_label = QLabel("Advisory only; explicit consent required for external cloud AI")
        self._ai_policy_label.setObjectName("SecondaryLabel")
        self._ai_policy_label.setWordWrap(True)
        ai_form.addRow("Safety Policy", self._ai_policy_label)
        ai_card.body_layout.addLayout(ai_form)

        self._ai_privacy_banner = Banner(
            "Financial data is never transmitted to external AI providers without explicit opt-in consent. "
            "To switch providers or review availability, open the AI Assistant page.",
            tone="info",
        )
        ai_card.body_layout.addWidget(self._ai_privacy_banner)
        layout.addWidget(ai_card)

        # 5. About GramCred
        about_card = SectionCard(
            "About GramCred",
            "Local-first financial intelligence desktop application",
        )
        about_form = QFormLayout()
        about_form.setSpacing(SPACING.sm)
        about_form.addRow("Application", QLabel(f"{__app_name__} v{__version__}"))
        about_form.addRow("Runtime", QLabel(f"Python {sys.version.split()[0]}"))
        about_form.addRow("Platform", QLabel(platform.platform()))
        self._schema_label = QLabel(f"v{LATEST_SCHEMA_VERSION}")
        self._schema_label.setObjectName("SecondaryLabel")
        about_form.addRow("Database Schema", self._schema_label)
        about_card.body_layout.addLayout(about_form)
        layout.addWidget(about_card)

        canvas_layout.addWidget(container)
        canvas_layout.addStretch()
        scroll.setWidget(canvas)
        self._sync_theme_controls()

    def _sync_theme_controls(self) -> None:
        self._theme_combo.blockSignals(True)
        idx = self._theme_combo.findData(self._theme.mode.value)
        if idx >= 0:
            self._theme_combo.setCurrentIndex(idx)
        self._theme_combo.blockSignals(False)

        resolved = "Dark Mode" if self._theme.is_dark else "Light Mode"
        self._active_theme_badge.set_tone(
            "info" if not self._theme.is_dark else "neutral",
            resolved,
        )

    def refresh(self) -> None:
        self._sync_theme_controls()

        if self._services is not None:
            self._backup_dir_label.setText(str(self._services.data_dir / "backups"))
            self._copy_backup_dir_btn.setEnabled(True)
            self._copy_backup_dir_btn.setText("Copy")
            schema_v = get_schema_version(self._services.conn)
            self._schema_label.setText(f"v{schema_v} (latest: v{LATEST_SCHEMA_VERSION})")

            ai_info = self._services.ai.get_active_provider_info()
            self._ai_provider_label.setText(ai_info.display_name)
            if ai_info.status == AiProviderStatus.AVAILABLE:
                self._ai_status_badge.set_tone("success", "Offline Available" if ai_info.is_offline else "Available")
            elif ai_info.status == AiProviderStatus.REQUIRES_CONSENT:
                self._ai_status_badge.set_tone("warning", "Consent Required")
            else:
                self._ai_status_badge.set_tone("danger", "Model Unavailable")
        else:
            self._backup_dir_label.setText("-")
            self._copy_backup_dir_btn.setEnabled(False)
            self._copy_backup_dir_btn.setText("Copy")
            self._ai_provider_label.setText("Sign in required")

        if self._services is None or self._services.key_manager is None:
            self._key_status_label.setText("Not configured")
            self._retained_label.setText("0")
            self._rotate_btn.setEnabled(False)
            self._vault_badge.set_tone("neutral", "Unbound")
            return

        km = self._services.key_manager
        if not km.is_initialized:
            self._key_status_label.setText("Uninitialized")
            self._retained_label.setText("0")
            self._rotate_btn.setEnabled(False)
            self._vault_badge.set_tone("warning", "Uninitialized")
            return

        self._key_status_label.setText(km.active_key_id)
        self._retained_label.setText(str(len(km.list_key_ids())))
        self._rotate_btn.setEnabled(True)
        self._vault_badge.set_tone("success", "AES-256-GCM Active")

    def _copy_backup_dir(self) -> None:
        full_path = self._backup_dir_label.text()
        if not full_path or full_path == "-":
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(full_path)
            self._copy_backup_dir_btn.setText("Copied")
            QTimer.singleShot(1800, self, self._reset_copy_backup_dir_btn)

    def _reset_copy_backup_dir_btn(self) -> None:
        self._copy_backup_dir_btn.setText("Copy")

    def _on_theme_changed(self) -> None:
        raw = str(self._theme_combo.currentData() or ThemeMode.SYSTEM.value)
        try:
            mode = ThemeMode(raw)
        except ValueError:
            return
        self._theme.set_mode(mode)
        if self._services is not None:
            with contextlib.suppress(OSError):
                save_theme_preference(self._services.data_dir, mode.value)
        self._sync_theme_controls()

    def _rotate_key(self) -> None:
        if self._services is None or self._services.key_manager is None:
            return
        reply = QMessageBox.warning(
            self,
            "Confirm Encryption Key Rotation",
            "Rotate the active encryption Root Key now?\n\n"
            "You will immediately receive a new Recovery Key that you must store offline. "
            "Historical keys remain retained so older backups and documents stay readable.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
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
