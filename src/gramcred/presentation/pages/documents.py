"""Documents vault page: encrypted attachments, integrity checks, and soft-archival."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gramcred.domain.entities.enterprise import DocumentIntegrityError, DocumentRecord
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.formatters import format_bytes
from gramcred.presentation.design_system.tokens import SPACING

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class DocumentsPage(QWidget):
    """Enterprise encrypted document vault management page."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._docs: list[DocumentRecord] = []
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
            title="Documents",
            subtitle="Encrypted enterprise attachments with SHA-256 integrity checks",
        )
        self._attach_btn = QPushButton("Attach Document")
        self._attach_btn.setObjectName("PrimaryButton")
        self._attach_btn.clicked.connect(self._attach_file)
        header.add_action(self._attach_btn)

        self._export_btn = QPushButton("Verify && Save Copy")
        self._export_btn.setObjectName("SecondaryButton")
        self._export_btn.clicked.connect(self._verify_and_save)
        header.add_action(self._export_btn)

        self._archive_btn = QPushButton("Archive")
        self._archive_btn.setObjectName("SecondaryButton")
        self._archive_btn.clicked.connect(self._archive_selected)
        header.add_action(self._archive_btn)
        layout.addWidget(header)

        row = QHBoxLayout()
        row.addWidget(QLabel("Enterprise:"))
        self._enterprise_combo = QComboBox()
        self._enterprise_combo.currentIndexChanged.connect(self._reload_docs)
        row.addWidget(self._enterprise_combo, 1)
        layout.addLayout(row)

        self._empty = EmptyState(
            icon_char="\u2750",
            title="No documents attached",
            message="Attach agreements, receipts, or KYC files to store them encrypted at rest.",
        )
        layout.addWidget(self._empty, 1)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(
            ["Filename", "Type", "Size", "Encrypted", "SHA-256"]
        )
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.setAlternatingRowColors(True)
        layout.addWidget(self._table, 1)

    def refresh(self) -> None:
        self._enterprise_combo.blockSignals(True)
        self._enterprise_combo.clear()
        has_ctx = self._services is not None and self._actor is not None
        self._attach_btn.setEnabled(has_ctx)
        self._export_btn.setEnabled(has_ctx)
        self._archive_btn.setEnabled(has_ctx)
        if has_ctx and self._services is not None and self._actor is not None:
            for ent in self._services.enterprises.list_enterprises(self._actor):
                self._enterprise_combo.addItem(f"{ent.code} — {ent.name}", ent.id)
        self._enterprise_combo.blockSignals(False)
        self._reload_docs()

    def _reload_docs(self) -> None:
        if self._services is None or self._actor is None:
            self._docs = []
            self._table.hide()
            self._empty.show()
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            self._docs = []
            self._table.hide()
            self._empty.show()
            return
        try:
            self._docs = self._services.enterprises.list_documents(self._actor, ent_id)
        except AuthorizationError:
            self._docs = []

        if not self._docs:
            self._table.setRowCount(0)
            self._table.hide()
            self._empty.show()
            return

        self._empty.hide()
        self._table.show()
        self._table.setRowCount(len(self._docs))
        for idx, doc in enumerate(self._docs):
            self._table.setItem(idx, 0, QTableWidgetItem(doc.filename))
            self._table.setItem(idx, 1, QTableWidgetItem(doc.mime_type))
            self._table.setItem(idx, 2, QTableWidgetItem(format_bytes(doc.size_bytes)))
            self._table.setItem(idx, 3, QTableWidgetItem("Yes" if doc.encrypted else "No"))
            self._table.setItem(idx, 4, QTableWidgetItem(doc.sha256[:16] + "..."))

    def _attach_file(self) -> None:
        if self._services is None or self._actor is None:
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            return
        file_path, _ = QFileDialog.getOpenFileName(self, "Select Document to Attach")
        if not file_path:
            return
        src = Path(file_path)
        try:
            self._services.enterprises.attach_document(
                self._actor,
                ent_id,
                filename=src.name,
                content=src.read_bytes(),
            )
            self._reload_docs()
        except (ValueError, OSError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Attach Error", str(exc))

    def _verify_and_save(self) -> None:
        if self._services is None or self._actor is None or not self._docs:
            return
        row = self._table.currentRow()
        if row < 0 or row >= len(self._docs):
            return
        doc = self._docs[row]
        dest, _ = QFileDialog.getSaveFileName(self, "Save Verified Copy", doc.filename)
        if not dest:
            return
        try:
            _, content = self._services.enterprises.read_document(self._actor, doc.id)
            Path(dest).write_bytes(content)
            QMessageBox.information(self, "Verified", f"Integrity verified and saved to:\n{dest}")
        except (DocumentIntegrityError, FileNotFoundError, AuthorizationError, OSError) as exc:
            QMessageBox.warning(self, "Verification Error", str(exc))

    def _archive_selected(self) -> None:
        if self._services is None or self._actor is None or not self._docs:
            return
        row = self._table.currentRow()
        if row < 0 or row >= len(self._docs):
            return
        doc = self._docs[row]
        try:
            self._services.enterprises.archive_document(self._actor, doc.id)
            self._reload_docs()
        except AuthorizationError as exc:
            QMessageBox.warning(self, "Permission Denied", str(exc))
