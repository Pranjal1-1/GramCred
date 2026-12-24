"""Administration page — Calm Precision Fintech redesign.

Provides secret-free system diagnostics, encrypted backup management,
confirmation-gated sync conflict resolution, RBAC-gated audit history,
and read-only user/role permission overview.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gramcred.domain.entities.identity import ROLE_PERMISSIONS, Permission, Role
from gramcred.infrastructure.database.identity_repositories import SqliteUserRepository
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.diagnostics import collect_diagnostics
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    KpiCard,
    SectionCard,
)
from gramcred.presentation.design_system.formatters import (
    format_bytes,
    format_datetime_human,
    format_evidence_text,
    humanize_label,
)
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    TYPOGRAPHY,
    ColorPalette,
)

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class AdminPage(QWidget):
    """Operational console for diagnostics, backups, conflicts, audit, and RBAC."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._palette: ColorPalette = LIGHT_PALETTE
        self._diag_json_text = ""
        self._setup_ui()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Re-apply theme colors to KPIs, banners, empty states, and status cells."""
        self._palette = palette
        for card in self._all_kpis:
            card.apply_theme(palette)
        for banner in self._all_banners:
            banner.apply_theme(palette)
        for empty in self._all_empties:
            empty.apply_theme(palette)
        if self._services is not None:
            self.refresh()

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        self._services = services
        self._actor = actor
        self.refresh()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        header = PageHeader(
            title="Administration",
            subtitle="System health diagnostics, encrypted backups, sync conflicts, audit history, and RBAC",
        )
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("SecondaryButton")
        refresh_btn.clicked.connect(self.refresh)
        header.add_action(refresh_btn)
        layout.addWidget(header)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_diagnostics_tab(), "Diagnostics")
        self._tabs.addTab(self._build_backups_tab(), "Backups")
        self._tabs.addTab(self._build_conflicts_tab(), "Sync Conflicts")
        self._tabs.addTab(self._build_audit_tab(), "Audit Log")
        self._tabs.addTab(self._build_roles_tab(), "Users && Roles")
        layout.addWidget(self._tabs, 1)

        self._all_kpis = (
            self._diag_schema_kpi,
            self._diag_integrity_kpi,
            self._diag_fk_kpi,
            self._diag_conflicts_kpi,
            self._bkp_total_kpi,
            self._bkp_verified_kpi,
            self._bkp_latest_kpi,
        )
        self._all_banners = (
            self._diag_banner,
            self._audit_perm_banner,
            self._users_perm_banner,
        )
        self._all_empties = (
            self._bkp_empty,
            self._conflicts_empty,
            self._audit_empty,
        )

    def _build_diagnostics_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING.sm, SPACING.md, SPACING.sm, SPACING.md)
        layout.setSpacing(SPACING.md)

        self._diag_banner = Banner(
            "Diagnostics are sanitized: no secrets, encryption keys, passwords, or financial figures are included.",
            tone="info",
        )
        layout.addWidget(self._diag_banner)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._diag_schema_kpi = KpiCard("Schema Version", "-", icon_name="admin", accent_tone="primary")
        self._diag_integrity_kpi = KpiCard("SQLite Integrity", "-", icon_name="shield_check", accent_tone="success")
        self._diag_fk_kpi = KpiCard("FK Violations", "-", icon_name="alert", accent_tone="success")
        self._diag_conflicts_kpi = KpiCard("Open Conflicts", "-", icon_name="refresh", accent_tone="info")
        for card in (
            self._diag_schema_kpi,
            self._diag_integrity_kpi,
            self._diag_fk_kpi,
            self._diag_conflicts_kpi,
        ):
            kpi_row.addWidget(card)
        layout.addLayout(kpi_row)

        summary_card = SectionCard("Runtime & Record Counts")
        self._diag_summary_label = QLabel("Bind services to inspect system diagnostics.")
        self._diag_summary_label.setObjectName("SecondaryLabel")
        self._diag_summary_label.setWordWrap(True)
        summary_card.body_layout.addWidget(self._diag_summary_label)
        layout.addWidget(summary_card)

        json_card = SectionCard("Raw Sanitized JSON Snapshot")
        copy_btn = QPushButton("Copy JSON")
        copy_btn.setObjectName("SecondaryButton")
        copy_btn.clicked.connect(self._copy_diagnostics_json)
        json_card.add_header_widget(copy_btn)

        self._diag_view = QTextEdit()
        self._diag_view.setObjectName("AdminDiagnosticsJson")
        self._diag_view.setReadOnly(True)
        self._diag_view.setMinimumHeight(290)
        self._diag_view.setStyleSheet(
            f"font-family: {TYPOGRAPHY.family_mono}; font-size: {TYPOGRAPHY.size_sm}px;"
        )
        json_card.body_layout.addWidget(self._diag_view)
        layout.addWidget(json_card)
        layout.addStretch()

        scroll.setWidget(panel)
        return scroll

    def _build_backups_tab(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING.sm, SPACING.md, SPACING.sm, SPACING.md)
        layout.setSpacing(SPACING.md)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._bkp_total_kpi = KpiCard("Total Backups", "0", icon_name="documents", accent_tone="primary")
        self._bkp_verified_kpi = KpiCard("Encrypted & Verified", "0", icon_name="shield_check", accent_tone="success")
        self._bkp_latest_kpi = KpiCard("Latest Backup", "None", icon_name="refresh", accent_tone="info")
        for card in (self._bkp_total_kpi, self._bkp_verified_kpi, self._bkp_latest_kpi):
            kpi_row.addWidget(card)
        layout.addLayout(kpi_row)

        bkp_card = SectionCard("Encrypted Local Backups", "AES-256-GCM encrypted snapshots verified with SHA-256")
        create_btn = QPushButton("Create Encrypted Backup")
        create_btn.setObjectName("PrimaryButton")
        create_btn.clicked.connect(self._create_backup)
        bkp_card.add_header_widget(create_btn)

        self._bkp_empty = EmptyState(
            icon_char="lock",
            title="No backups recorded yet",
            message="Create an encrypted local backup to protect your financial records and metadata.",
            action_label="Create Encrypted Backup",
        )
        self._bkp_empty.action_requested.connect(self._create_backup)
        bkp_card.body_layout.addWidget(self._bkp_empty, 1)

        self._backups_table = QTableWidget(0, 6)
        self._backups_table.setHorizontalHeaderLabels(
            ["ID", "Size", "Encrypted", "Verified", "SHA-256", "Created"]
        )
        self._backups_table.verticalHeader().setVisible(False)
        self._backups_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._backups_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._backups_table.setAlternatingRowColors(True)
        self._backups_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._backups_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._backups_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._backups_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._backups_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._backups_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        bkp_card.body_layout.addWidget(self._backups_table, 1)
        layout.addWidget(bkp_card, 1)
        return panel

    def _build_conflicts_tab(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING.sm, SPACING.md, SPACING.sm, SPACING.md)
        layout.setSpacing(SPACING.md)

        card = SectionCard("Open Sync Conflicts", "Review and resolve conflicting device events")
        self._conflicts_empty = EmptyState(
            icon_char="check",
            title="No open sync conflicts",
            message="All local and remote device synchronization events are currently in agreement.",
        )
        card.body_layout.addWidget(self._conflicts_empty, 1)

        self._conflicts_table = QTableWidget(0, 4)
        self._conflicts_table.setHorizontalHeaderLabels(["ID", "Entity", "Event ID", "Status"])
        self._conflicts_table.verticalHeader().setVisible(False)
        self._conflicts_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._conflicts_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._conflicts_table.setAlternatingRowColors(True)
        self._conflicts_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        card.body_layout.addWidget(self._conflicts_table, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._keep_local_btn = QPushButton("Keep Local")
        self._keep_local_btn.setObjectName("SecondaryButton")
        self._keep_local_btn.clicked.connect(lambda: self._resolve_selected("keep_local"))
        btn_row.addWidget(self._keep_local_btn)

        self._accept_remote_btn = QPushButton("Accept Remote")
        self._accept_remote_btn.setObjectName("SecondaryButton")
        self._accept_remote_btn.clicked.connect(lambda: self._resolve_selected("accept_remote"))
        btn_row.addWidget(self._accept_remote_btn)
        card.body_layout.addLayout(btn_row)
        layout.addWidget(card, 1)
        return panel

    def _build_audit_tab(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING.sm, SPACING.md, SPACING.sm, SPACING.md)
        layout.setSpacing(SPACING.md)

        self._audit_perm_banner = Banner(
            "You do not have permission (audit:read) to inspect the audit log.",
            tone="warning",
        )
        self._audit_perm_banner.hide()
        layout.addWidget(self._audit_perm_banner)

        card = SectionCard("Audit Trail", "Recent immutable security, financial, and operational events")
        self._audit_filter_combo = QComboBox()
        self._audit_filter_combo.addItem("All Events", "")
        self._audit_filter_combo.currentIndexChanged.connect(self._refresh_audit_log)
        card.add_header_widget(self._audit_filter_combo)

        self._audit_empty = EmptyState(
            icon_char="reports",
            title="No audit events found",
            message="Security and operational actions will appear here automatically.",
        )
        card.body_layout.addWidget(self._audit_empty, 1)

        self._audit_table = QTableWidget(0, 5)
        self._audit_table.setHorizontalHeaderLabels(
            ["Timestamp", "Event Type", "Actor", "Entity", "Summary"]
        )
        self._audit_table.verticalHeader().setVisible(False)
        self._audit_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._audit_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._audit_table.setAlternatingRowColors(True)
        self._audit_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._audit_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._audit_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._audit_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._audit_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        card.body_layout.addWidget(self._audit_table, 1)
        layout.addWidget(card, 1)
        return panel

    def _build_roles_tab(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING.sm, SPACING.md, SPACING.sm, SPACING.md)
        layout.setSpacing(SPACING.md)

        self._users_perm_banner = Banner(
            "User account listing requires user:manage, role:assign, or audit:read permission.",
            tone="warning",
        )
        self._users_perm_banner.hide()
        layout.addWidget(self._users_perm_banner)

        users_card = SectionCard(
            "Registered User Accounts",
            "Password hashes, MFA secrets, and cryptographic keys are never displayed",
        )
        self._users_table = QTableWidget(0, 6)
        self._users_table.setHorizontalHeaderLabels(
            ["Username", "Display Name", "Roles", "Status", "MFA", "Created"]
        )
        self._users_table.verticalHeader().setVisible(False)
        self._users_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._users_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._users_table.setAlternatingRowColors(True)
        self._users_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._users_table.setMaximumHeight(220)
        users_card.body_layout.addWidget(self._users_table)
        layout.addWidget(users_card)

        roles_card = SectionCard(
            "Role Permission Matrix (Read-Only)",
            "Authoritative RBAC permissions enforced across application services",
        )
        self._roles_table = QTableWidget(len(Role), 3)
        self._roles_table.setHorizontalHeaderLabels(["Role", "Permission Count", "Granted Capabilities"])
        self._roles_table.verticalHeader().setVisible(False)
        self._roles_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._roles_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._roles_table.setAlternatingRowColors(True)
        self._roles_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._roles_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._roles_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for idx, role in enumerate(Role):
            perms = sorted(p.value for p in ROLE_PERMISSIONS.get(role, frozenset()))
            self._roles_table.setItem(idx, 0, QTableWidgetItem(humanize_label(role.value)))
            count_item = QTableWidgetItem(str(len(perms)))
            count_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._roles_table.setItem(idx, 1, count_item)
            summary = ", ".join(perms) if len(perms) <= 8 else f"{', '.join(perms[:8])} (+{len(perms) - 8} more)"
            cap_item = QTableWidgetItem(summary)
            cap_item.setToolTip("\n".join(perms))
            self._roles_table.setItem(idx, 2, cap_item)
        roles_card.body_layout.addWidget(self._roles_table, 1)
        layout.addWidget(roles_card, 1)
        return panel

    def refresh(self) -> None:
        if self._services is None:
            self._diag_view.setPlainText("Services not bound.")
            self._backups_table.setRowCount(0)
            self._conflicts_table.setRowCount(0)
            self._audit_table.setRowCount(0)
            self._users_table.setRowCount(0)
            return

        # 1. Diagnostics
        diag = collect_diagnostics(self._services.conn)
        self._diag_json_text = json.dumps(diag, indent=2)
        self._diag_view.setPlainText(self._diag_json_text)

        db_info = diag["database"]
        counts = diag["counts"]
        self._diag_schema_kpi.set_value(
            f"v{db_info['schema_version']}",
            hint=f"Latest: v{db_info['latest_schema_version']}",
        )
        ok = bool(db_info["integrity_ok"])
        self._diag_integrity_kpi.set_value("Healthy" if ok else "Issue Found")
        self._diag_integrity_kpi.set_tone("success" if ok else "danger")

        fk_viol = int(db_info["foreign_key_violations"])
        self._diag_fk_kpi.set_value(str(fk_viol))
        self._diag_fk_kpi.set_tone("success" if fk_viol == 0 else "danger")

        open_conflicts = int(counts["sync_conflicts_open"])
        self._diag_conflicts_kpi.set_value(str(open_conflicts))
        self._diag_conflicts_kpi.set_tone("info" if open_conflicts == 0 else "warning")

        self._diag_summary_label.setText(
            f"App: {diag['app']} v{diag['version']}   |   Python: {diag['python']}   |   "
            f"Platform: {diag['platform']}\n"
            f"Users: {counts['users']}   |   Devices: {counts['devices']}   |   "
            f"Enterprises: {counts['enterprises']}   |   Transactions: {counts['transactions']}   |   "
            f"Reports: {counts['reports']}   |   Backups: {counts['backups']}   |   "
            f"Audit Events: {counts['audit_events']}   |   Sync Pending: {counts['sync_pending']}"
        )

        # 2. Backups
        backups = self._services.backups.list_backups(limit=25)
        verified_enc = sum(1 for b in backups if b.encrypted and b.verified)
        self._bkp_total_kpi.set_value(str(len(backups)))
        self._bkp_verified_kpi.set_value(f"{verified_enc} / {len(backups)}" if backups else "0")
        self._bkp_latest_kpi.set_value(
            format_datetime_human(backups[0].created_at, include_time=False) if backups else "None"
        )
        if not backups:
            self._backups_table.setRowCount(0)
            self._backups_table.hide()
            self._bkp_empty.show()
        else:
            self._bkp_empty.hide()
            self._backups_table.show()
            self._backups_table.setRowCount(len(backups))
            p = self._palette
            for idx, b in enumerate(backups):
                self._backups_table.setItem(idx, 0, QTableWidgetItem(b.id))
                size_item = QTableWidgetItem(format_bytes(b.size_bytes))
                size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._backups_table.setItem(idx, 1, size_item)

                enc_item = QTableWidgetItem("Yes" if b.encrypted else "No")
                enc_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                enc_item.setForeground(QColor((p.success if b.encrypted else p.warning).hex()))
                self._backups_table.setItem(idx, 2, enc_item)

                ver_item = QTableWidgetItem("Yes" if b.verified else "No")
                ver_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                ver_item.setForeground(QColor((p.success if b.verified else p.warning).hex()))
                self._backups_table.setItem(idx, 3, ver_item)

                sha_item = QTableWidgetItem(b.sha256[:16] + "...")
                sha_item.setToolTip(b.sha256)
                self._backups_table.setItem(idx, 4, sha_item)
                self._backups_table.setItem(idx, 5, QTableWidgetItem(format_datetime_human(b.created_at)))

        # 3. Sync conflicts
        conflicts = self._services.sync.list_open_conflicts()
        has_conflicts = bool(conflicts)
        self._keep_local_btn.setEnabled(has_conflicts)
        self._accept_remote_btn.setEnabled(has_conflicts)
        if not conflicts:
            self._conflicts_table.setRowCount(0)
            self._conflicts_table.hide()
            self._conflicts_empty.show()
        else:
            self._conflicts_empty.hide()
            self._conflicts_table.show()
            self._conflicts_table.setRowCount(len(conflicts))
            for idx, c in enumerate(conflicts):
                self._conflicts_table.setItem(idx, 0, QTableWidgetItem(c.id))
                self._conflicts_table.setItem(idx, 1, QTableWidgetItem(f"{c.entity_type}:{c.entity_id}"))
                self._conflicts_table.setItem(idx, 2, QTableWidgetItem(c.event_id))
                self._conflicts_table.setItem(idx, 3, QTableWidgetItem(humanize_label(c.status)))

        # 4. Audit log (RBAC-gated)
        self._refresh_audit_log()

        # 5. Users list (RBAC-gated, strictly non-secret fields)
        self._refresh_users()

    def _refresh_audit_log(self) -> None:
        if self._services is None or self._actor is None:
            return
        can_read = Permission.AUDIT_READ in self._actor.permissions
        self._audit_perm_banner.setVisible(not can_read)
        if not can_read:
            self._audit_table.setRowCount(0)
            self._audit_table.hide()
            self._audit_empty.hide()
            return

        logger = SqliteAuditLogger(self._services.conn)
        all_events = logger.list_events(limit=100)

        # Populate event type filter options once per refresh while keeping current choice.
        current_type = str(self._audit_filter_combo.currentData() or "")
        types = sorted({e.event_type for e in all_events})
        self._audit_filter_combo.blockSignals(True)
        self._audit_filter_combo.clear()
        self._audit_filter_combo.addItem("All Events", "")
        sel = 0
        for idx, etype in enumerate(types, start=1):
            self._audit_filter_combo.addItem(etype, etype)
            if etype == current_type:
                sel = idx
        self._audit_filter_combo.setCurrentIndex(sel)
        self._audit_filter_combo.blockSignals(False)

        filtered = [e for e in all_events if not current_type or e.event_type == current_type]
        if not filtered:
            self._audit_table.setRowCount(0)
            self._audit_table.hide()
            self._audit_empty.show()
            return

        self._audit_empty.hide()
        self._audit_table.show()
        self._audit_table.setRowCount(len(filtered))
        for idx, ev in enumerate(filtered):
            self._audit_table.setItem(idx, 0, QTableWidgetItem(format_datetime_human(ev.created_at)))
            self._audit_table.setItem(idx, 1, QTableWidgetItem(ev.event_type))

            actor_short = ev.actor if len(ev.actor) <= 16 else f"{ev.actor[:14]}..."
            actor_item = QTableWidgetItem(actor_short)
            actor_item.setToolTip(ev.actor)
            self._audit_table.setItem(idx, 2, actor_item)

            entity_full = f"{ev.entity_type}:{ev.entity_id}"
            entity_short = f"{ev.entity_type}:{ev.entity_id[:6]}"
            entity_item = QTableWidgetItem(entity_short)
            entity_item.setToolTip(entity_full)
            self._audit_table.setItem(idx, 3, entity_item)

            formatted_summary = format_evidence_text(ev.summary)
            summary_item = QTableWidgetItem(formatted_summary)
            summary_item.setToolTip(formatted_summary)
            self._audit_table.setItem(idx, 4, summary_item)

    def _refresh_users(self) -> None:
        if self._services is None or self._actor is None:
            return
        allowed = bool(
            self._actor.permissions
            & {Permission.USER_MANAGE, Permission.ROLE_ASSIGN, Permission.AUDIT_READ}
        )
        self._users_perm_banner.setVisible(not allowed)
        if not allowed:
            self._users_table.setRowCount(0)
            self._users_table.hide()
            return

        users = SqliteUserRepository(self._services.conn).list_users(limit=100)
        self._users_table.show()
        self._users_table.setRowCount(len(users))
        p = self._palette
        for idx, user in enumerate(users):
            self._users_table.setItem(idx, 0, QTableWidgetItem(user.username))
            self._users_table.setItem(idx, 1, QTableWidgetItem(user.display_name))
            roles_txt = ", ".join(humanize_label(r.value) for r in sorted(user.roles, key=lambda r: r.value))
            self._users_table.setItem(idx, 2, QTableWidgetItem(roles_txt or "-"))
            status_item = QTableWidgetItem("Active" if user.is_active else "Inactive")
            status_item.setForeground(QColor((p.success if user.is_active else p.danger).hex()))
            self._users_table.setItem(idx, 3, status_item)
            self._users_table.setItem(idx, 4, QTableWidgetItem("Enabled" if user.mfa_enabled else "Off"))
            self._users_table.setItem(idx, 5, QTableWidgetItem(format_datetime_human(user.created_at, include_time=False)))

    def _copy_diagnostics_json(self) -> None:
        if not self._diag_json_text:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._diag_json_text)
            QMessageBox.information(
                self,
                "Copied",
                "Sanitized diagnostics JSON copied to clipboard.",
            )

    def _create_backup(self) -> None:
        if self._services is None:
            return
        try:
            rec = self._services.backups.create_backup(note="Manual backup from Administration")
            QMessageBox.information(
                self,
                "Backup Created",
                f"Backup ID: {rec.id}\nEncrypted: {'Yes' if rec.encrypted else 'No'}",
            )
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Backup Error", str(exc))

    def _resolve_selected(self, resolution: str) -> None:
        if self._services is None or self._actor is None:
            return
        row = self._conflicts_table.currentRow()
        if row < 0:
            return
        item = self._conflicts_table.item(row, 0)
        if item is None:
            return
        label = "Keep Local version" if resolution == "keep_local" else "Accept Remote version"
        reply = QMessageBox.question(
            self,
            "Confirm Conflict Resolution",
            f"Resolve conflict '{item.text()}' by choosing '{label}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self._services.sync.resolve_conflict(self._actor, item.text(), resolution=resolution)
        self.refresh()
