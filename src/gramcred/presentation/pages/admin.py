"""Administration page: secret-free diagnostics, encrypted backups, and sync conflicts."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gramcred.infrastructure.diagnostics import collect_diagnostics
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.formatters import format_datetime_human
from gramcred.presentation.design_system.tokens import SPACING

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class AdminPage(QWidget):
    """Operational console for diagnostics, backups, and sync conflict resolution."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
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
            title="Administration",
            subtitle="System health diagnostics, encrypted backups, and sync conflicts",
        )
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("SecondaryButton")
        refresh_btn.clicked.connect(self.refresh)
        header.add_action(refresh_btn)
        layout.addWidget(header)

        tabs = QTabWidget()
        tabs.addTab(self._build_diagnostics_tab(), "Diagnostics")
        tabs.addTab(self._build_backups_tab(), "Backups")
        tabs.addTab(self._build_conflicts_tab(), "Sync Conflicts")
        layout.addWidget(tabs, 1)

    def _build_diagnostics_tab(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        self._diag_view = QTextEdit()
        self._diag_view.setReadOnly(True)
        layout.addWidget(self._diag_view)
        return panel

    def _build_backups_tab(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        btn_row = QHBoxLayout()
        create_btn = QPushButton("Create Encrypted Backup")
        create_btn.setObjectName("PrimaryButton")
        create_btn.clicked.connect(self._create_backup)
        btn_row.addWidget(create_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self._backups_table = QTableWidget(0, 4)
        self._backups_table.setHorizontalHeaderLabels(["ID", "Encrypted", "Verified", "Created"])
        self._backups_table.verticalHeader().setVisible(False)
        self._backups_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._backups_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._backups_table)
        return panel

    def _build_conflicts_tab(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        self._conflicts_table = QTableWidget(0, 4)
        self._conflicts_table.setHorizontalHeaderLabels(["ID", "Entity", "Event ID", "Status"])
        self._conflicts_table.verticalHeader().setVisible(False)
        self._conflicts_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._conflicts_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._conflicts_table)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        keep_btn = QPushButton("Keep Local")
        keep_btn.setObjectName("SecondaryButton")
        keep_btn.clicked.connect(lambda: self._resolve_selected("keep_local"))
        btn_row.addWidget(keep_btn)
        remote_btn = QPushButton("Accept Remote")
        remote_btn.setObjectName("SecondaryButton")
        remote_btn.clicked.connect(lambda: self._resolve_selected("accept_remote"))
        btn_row.addWidget(remote_btn)
        layout.addLayout(btn_row)
        return panel

    def refresh(self) -> None:
        if self._services is None:
            self._diag_view.setPlainText("Services not bound.")
            self._backups_table.setRowCount(0)
            self._conflicts_table.setRowCount(0)
            return

        diag = collect_diagnostics(self._services.conn)
        self._diag_view.setPlainText(json.dumps(diag, indent=2))

        backups = self._services.backups.list_backups(limit=25)
        self._backups_table.setRowCount(len(backups))
        for idx, b in enumerate(backups):
            self._backups_table.setItem(idx, 0, QTableWidgetItem(b.id))
            self._backups_table.setItem(idx, 1, QTableWidgetItem("Yes" if b.encrypted else "No"))
            self._backups_table.setItem(idx, 2, QTableWidgetItem("Yes" if b.verified else "No"))
            self._backups_table.setItem(idx, 3, QTableWidgetItem(format_datetime_human(b.created_at)))

        conflicts = self._services.sync.list_open_conflicts()
        self._conflicts_table.setRowCount(len(conflicts))
        for idx, c in enumerate(conflicts):
            self._conflicts_table.setItem(idx, 0, QTableWidgetItem(c.id))
            self._conflicts_table.setItem(idx, 1, QTableWidgetItem(f"{c.entity_type}:{c.entity_id}"))
            self._conflicts_table.setItem(idx, 2, QTableWidgetItem(c.event_id))
            self._conflicts_table.setItem(idx, 3, QTableWidgetItem(c.status))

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
        self._services.sync.resolve_conflict(self._actor, item.text(), resolution=resolution)
        self.refresh()
