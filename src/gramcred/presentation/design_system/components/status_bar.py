"""GramCred status bar component with independent persistent health indicators.

Separates connection status, database integrity status, transient notifications,
and event-driven encrypted vault status (SH-03) so temporary messages never
overwrite persistent database or vault health.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontMetrics, QResizeEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QWidget

from gramcred import __app_name__, __version__
from gramcred.presentation.design_system.event_bus import (
    AppEventBus,
    Subscription,
    VaultStateChanged,
)
from gramcred.presentation.design_system.icons import render_icon_pixmap
from gramcred.presentation.design_system.tokens import (
    CONTROLS,
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QObject

_MAX_VAULT_LABEL_CHARS = 44


class StatusBar(QFrame):
    """Application status bar showing connection, DB health, transient text, vault state, and version."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusBar")
        self.setAccessibleName("Application status bar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(CONTROLS.statusbar_height)

        self._palette: ColorPalette = LIGHT_PALETTE
        self._is_online = False
        self._db_ok: bool | None = None
        self._db_message = "Database status unavailable"
        self._vault_ok: bool | None = None
        self._vault_message = "Vault status unavailable"
        self._transient_raw = ""
        self._event_bus: AppEventBus | None = None
        self._vault_sub: Subscription | None = None

        self._transient_timer = QTimer(self)
        self._transient_timer.setSingleShot(True)
        self._transient_timer.timeout.connect(self.clear_message)

        self._setup_ui()
        self.apply_theme(self._palette)

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACING.base, 0, SPACING.base, 0)
        layout.setSpacing(SPACING.sm)

        # Connection status
        self._conn_dot = QLabel("\u25cf")
        self._conn_dot.setObjectName("StatusBarDot")
        layout.addWidget(self._conn_dot)

        self._conn_label = QLabel("Offline mode")
        self._conn_label.setObjectName("StatusBarLabel")
        self._conn_label.setAccessibleName("Connection status")
        layout.addWidget(self._conn_label)

        sep1 = QLabel("|")
        sep1.setObjectName("StatusBarSep")
        layout.addWidget(sep1)

        # Persistent database health indicator (never overwritten by transient messages)
        self._db_icon = QLabel()
        self._db_icon.setFixedSize(12, 12)
        self._db_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._db_icon)

        # Keep ``_db_label`` attribute name for existing test compatibility.
        self._db_label = QLabel(self._db_message)
        self._db_label.setObjectName("StatusBarLabel")
        self._db_label.setAccessibleName("Database health status")
        layout.addWidget(self._db_label)

        # Dedicated elided transient message area (stretches between DB health & vault state)
        self._transient_label = QLabel("")
        self._transient_label.setObjectName("StatusBarTransient")
        self._transient_label.setAccessibleName("Transient status message")
        self._transient_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._transient_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self._transient_label.setMinimumWidth(0)
        layout.addWidget(self._transient_label, 1)

        # Independent event-driven encrypted vault indicator (SH-03)
        self._enc_icon = QLabel()
        self._enc_icon.setFixedSize(12, 12)
        self._enc_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._enc_icon)

        self._enc_label = QLabel(self._vault_message)
        self._enc_label.setObjectName("StatusBarLabel")
        self._enc_label.setAccessibleName("Encrypted vault status")
        layout.addWidget(self._enc_label)

        sep2 = QLabel("|")
        sep2.setObjectName("StatusBarSep")
        layout.addWidget(sep2)

        self._version_label = QLabel(f"{__app_name__} v{__version__}")
        self._version_label.setObjectName("StatusBarLabel")
        self._version_label.setAccessibleName("Application version")
        layout.addWidget(self._version_label)

    def bind_event_bus(self, event_bus: AppEventBus, *, owner: QObject | None = None) -> None:
        """Subscribe to ``VaultStateChanged`` events on ``event_bus``."""
        self.unbind_event_bus()
        self._event_bus = event_bus
        self._vault_sub = event_bus.subscribe(
            VaultStateChanged,
            self._on_vault_state_changed,
            owner=owner or self,
        )

    def unbind_event_bus(self) -> None:
        """Remove any active ``VaultStateChanged`` subscription."""
        if self._event_bus is not None and self._vault_sub is not None:
            self._event_bus.unsubscribe(self._vault_sub)
        self._vault_sub = None
        self._event_bus = None

    def _on_vault_state_changed(self, event: VaultStateChanged) -> None:
        self.set_vault_status(event.ok, event.message)

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._refresh_visuals()

    def _refresh_visuals(self) -> None:
        p = self._palette

        dot_color = p.status_online.hex() if self._is_online else p.status_offline.hex()
        self._conn_dot.setStyleSheet(f"font-size: 9px; color: {dot_color};")

        # Database health icon + tone
        if self._db_ok is True:
            db_icon, db_color, db_tone = "check", p.success.hex(), "normal"
        elif self._db_ok is False:
            db_icon, db_color, db_tone = "alert", p.danger.hex(), "danger"
        else:
            db_icon, db_color, db_tone = "info", p.text_tertiary.hex(), "normal"
        self._db_icon.setPixmap(render_icon_pixmap(db_icon, db_color, size=12))
        self._set_label_tone(self._db_label, db_tone)

        # Vault encryption icon + tone
        if self._vault_ok is True:
            enc_icon, enc_color, enc_tone = "shield_check", p.success.hex(), "normal"
        elif self._vault_ok is False:
            enc_icon, enc_color, enc_tone = "alert", p.danger.hex(), "danger"
        else:
            enc_icon, enc_color, enc_tone = "lock", p.text_tertiary.hex(), "normal"
        self._enc_icon.setPixmap(render_icon_pixmap(enc_icon, enc_color, size=12))
        self._set_label_tone(self._enc_label, enc_tone)

        self._render_transient_text()

    def _set_label_tone(self, label: QLabel, tone: str) -> None:
        if label.property("tone") != tone:
            label.setProperty("tone", tone)
            label.style().unpolish(label)
            label.style().polish(label)

    def set_connection_status(self, online: bool) -> None:
        self._is_online = online
        self._conn_label.setText("Online" if online else "Offline mode")
        self._conn_label.setToolTip(
            "Online sync enabled" if online else "Local offline-first mode"
        )
        self._refresh_visuals()

    def set_database_status(self, ok: bool | None, message: str = "") -> None:
        """Update persistent database integrity/readiness independently of vault/transient text."""
        self._db_ok = ok
        if ok is True:
            self._db_message = message or "Database ready"
        elif ok is False:
            self._db_message = message or "Database error"
        else:
            self._db_message = message or "Database status unavailable"
        self._db_label.setText(self._db_message)
        self._db_label.setToolTip(self._db_message)
        self._db_label.setAccessibleDescription(self._db_message)
        self._refresh_visuals()

    def set_vault_status(self, ok: bool | None, message: str = "") -> None:
        """Update persistent encrypted vault state from authoritative events (SH-03)."""
        self._vault_ok = ok
        clean = " ".join(message.split())
        if ok is True:
            label_text = "Encrypted vault active"
            tip = f"Encrypted vault active — {clean}" if clean else "Encrypted vault active"
        elif ok is False:
            raw_error = clean or "Vault save error"
            label_text = _truncate_label(raw_error, _MAX_VAULT_LABEL_CHARS)
            tip = f"Encrypted vault error — {raw_error}"
        else:
            label_text = clean or "Vault status unavailable"
            tip = "Encrypted vault state has not been reported yet."
        self._vault_message = label_text
        self._enc_label.setText(label_text)
        self._enc_label.setToolTip(tip)
        self._enc_label.setAccessibleDescription(tip)
        self._refresh_visuals()

    def set_message(self, text: str, *, duration_ms: int = 4000) -> None:
        """Show an auto-clearing transient hint without altering DB or vault health."""
        self._transient_raw = " ".join(text.split())
        self._transient_label.setToolTip(self._transient_raw)
        self._render_transient_text()
        self._transient_timer.stop()
        if self._transient_raw and duration_ms > 0:
            self._transient_timer.start(duration_ms)

    def clear_message(self) -> None:
        """Clear the transient message area without affecting persistent health."""
        self._transient_timer.stop()
        self._transient_raw = ""
        self._transient_label.setToolTip("")
        self._transient_label.setText("")

    def _render_transient_text(self) -> None:
        if not self._transient_raw:
            self._transient_label.setText("")
            return
        # Subtract actual QSS padding/borders via contentsRect() (DPI-exact).
        avail = max(0, self._transient_label.contentsRect().width())
        if avail <= 0:
            avail = max(0, self._transient_label.width() - (SPACING.md * 2))
        if avail <= 0:
            self._transient_label.setText(self._transient_raw)
            return
        metrics = QFontMetrics(self._transient_label.font())
        display = f"\u00b7  {self._transient_raw}"
        elided = metrics.elidedText(display, Qt.TextElideMode.ElideRight, avail)
        self._transient_label.setText(elided)

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._transient_raw:
            self._render_transient_text()


def _truncate_label(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return f"{text[: max_chars - 1].rstrip()}\u2026"
