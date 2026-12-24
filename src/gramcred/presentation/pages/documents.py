"""Documents vault page — Calm Precision Fintech redesign.

Provides encrypted enterprise attachment management with KPI summary,
search and file-type filtering, master-detail metadata inspector,
SHA-256 verification, and confirmation-gated soft archival.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gramcred.domain.entities.enterprise import DocumentIntegrityError, DocumentRecord
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    KpiCard,
    SectionCard,
    StatusBadge,
)
from gramcred.presentation.design_system.formatters import (
    format_bytes,
    format_datetime_human,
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


def _classify_doc_category(doc: DocumentRecord) -> str:
    """Classify a document into a UI filter category based on MIME type or extension."""
    mime = doc.mime_type.lower()
    ext = Path(doc.filename).suffix.lower()
    if "pdf" in mime or ext == ".pdf":
        return "pdf"
    if mime.startswith("image/") or ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}:
        return "image"
    if (
        "spreadsheet" in mime
        or "excel" in mime
        or "csv" in mime
        or ext in {".csv", ".xlsx", ".xls", ".ods"}
    ):
        return "spreadsheet"
    return "other"


class DocumentsPage(QWidget):
    """Enterprise encrypted document vault management page."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._docs: list[DocumentRecord] = []
        self._filtered_docs: list[DocumentRecord] = []
        self._palette: ColorPalette = LIGHT_PALETTE
        self._setup_ui()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Re-apply theme colors to KPIs, empty state, and encryption status text."""
        self._palette = palette
        for card in self._kpi_cards:
            card.apply_theme(palette)
        self._empty.apply_theme(palette)
        self._render_table()
        self._update_inspector()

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
            subtitle="Encrypted enterprise attachments with SHA-256 integrity verification",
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

        # KPI Summary Strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._total_kpi = KpiCard(
            "Total Documents",
            "0",
            hint="Selected enterprise vault",
            icon_name="documents",
            accent_tone="primary",
        )
        self._encrypted_kpi = KpiCard(
            "Encrypted at Rest",
            "0",
            hint="Verified from stored records",
            icon_name="shield_check",
            accent_tone="success",
        )
        self._storage_kpi = KpiCard(
            "Total Storage",
            "0 B",
            hint="Original attachment size",
            icon_name="wallet",
            accent_tone="info",
        )
        self._kpi_cards = (self._total_kpi, self._encrypted_kpi, self._storage_kpi)
        for card in self._kpi_cards:
            kpi_row.addWidget(card)
        layout.addLayout(kpi_row)

        # Filter toolbar card
        filter_card = QFrame()
        filter_card.setObjectName("SectionCard")
        filter_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        filter_row = QHBoxLayout(filter_card)
        filter_row.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        filter_row.setSpacing(SPACING.sm)

        ent_lbl = QLabel("Enterprise:")
        ent_lbl.setObjectName("SecondaryLabel")
        filter_row.addWidget(ent_lbl)
        self._enterprise_combo = QComboBox()
        self._enterprise_combo.setObjectName("DocsEnterpriseCombo")
        self._enterprise_combo.currentIndexChanged.connect(self._reload_docs)
        filter_row.addWidget(self._enterprise_combo, 2)

        self._search_input = QLineEdit()
        self._search_input.setObjectName("DocsSearchInput")
        self._search_input.setPlaceholderText("Search filename or MIME type...")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(self._apply_filters)
        filter_row.addWidget(self._search_input, 2)

        cat_lbl = QLabel("Type:")
        cat_lbl.setObjectName("SecondaryLabel")
        filter_row.addWidget(cat_lbl)
        self._category_combo = QComboBox()
        self._category_combo.setObjectName("DocsCategoryCombo")
        self._category_combo.addItem("All Types", "all")
        self._category_combo.addItem("PDF", "pdf")
        self._category_combo.addItem("Images", "image")
        self._category_combo.addItem("Spreadsheets", "spreadsheet")
        self._category_combo.addItem("Text & Other", "other")
        self._category_combo.currentIndexChanged.connect(self._apply_filters)
        filter_row.addWidget(self._category_combo, 1)
        layout.addWidget(filter_card)

        # Error / status message area
        self._error_label = QLabel("")
        self._error_label.setObjectName("SecondaryLabel")
        self._error_label.setWordWrap(True)
        self._error_label.hide()
        layout.addWidget(self._error_label)

        # Master-detail splitter: Table | Document Details Inspector
        splitter = QSplitter(Qt.Orientation.Horizontal)

        list_card = SectionCard("Attachments")
        self._empty = EmptyState(
            icon_char="documents",
            title="No documents attached",
            message="Attach agreements, receipts, or KYC files to store them encrypted at rest.",
            action_label="Attach Document",
        )
        self._empty.action_requested.connect(self._attach_file)
        list_card.body_layout.addWidget(self._empty, 1)

        self._table = QTableWidget(0, 5)
        self._table.setObjectName("DocumentsTable")
        self._table.setHorizontalHeaderLabels(
            ["Filename", "Type", "Size", "Encrypted", "SHA-256"]
        )
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setAlternatingRowColors(True)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._table.itemSelectionChanged.connect(self._update_inspector)
        list_card.body_layout.addWidget(self._table, 1)
        splitter.addWidget(list_card)

        # Detail inspector panel
        inspector_card = SectionCard("Document Details")
        inspector_card.setMinimumWidth(308)
        inspector_card.setMaximumWidth(400)

        self._detail_placeholder = QLabel("Select a document to inspect its metadata and integrity fingerprint.")
        self._detail_placeholder.setObjectName("MutedLabel")
        self._detail_placeholder.setWordWrap(True)
        inspector_card.body_layout.addWidget(self._detail_placeholder)

        self._detail_body = QWidget()
        detail_vbox = QVBoxLayout(self._detail_body)
        detail_vbox.setContentsMargins(0, 0, 0, 0)
        detail_vbox.setSpacing(SPACING.sm)

        self._detail_badge = StatusBadge("Unknown", tone="neutral")
        detail_vbox.addWidget(self._detail_badge, alignment=Qt.AlignmentFlag.AlignLeft)

        form = QFormLayout()
        form.setSpacing(SPACING.sm)
        self._d_filename = QLabel("-")
        self._d_filename.setWordWrap(True)
        self._d_mime = QLabel("-")
        self._d_mime.setWordWrap(True)
        self._d_size = QLabel("-")
        self._d_uploaded = QLabel("-")
        self._d_sha = QLabel("-")
        self._d_sha.setObjectName("MonoLabel")
        self._d_sha.setWordWrap(True)
        self._d_sha.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._d_sha.setStyleSheet(f"font-size: {TYPOGRAPHY.size_xs}px;")

        form.addRow("Filename:", self._d_filename)
        form.addRow("MIME Type:", self._d_mime)
        form.addRow("Size:", self._d_size)
        form.addRow("Uploaded:", self._d_uploaded)
        form.addRow("SHA-256:", self._d_sha)
        detail_vbox.addLayout(form)

        action_col = QVBoxLayout()
        action_col.setSpacing(SPACING.xs)
        self._insp_export_btn = QPushButton("Verify && Save Copy")
        self._insp_export_btn.setObjectName("SecondaryButton")
        self._insp_export_btn.clicked.connect(self._verify_and_save)
        action_col.addWidget(self._insp_export_btn)

        self._insp_archive_btn = QPushButton("Archive Document")
        self._insp_archive_btn.setObjectName("SecondaryButton")
        self._insp_archive_btn.clicked.connect(self._archive_selected)
        action_col.addWidget(self._insp_archive_btn)
        detail_vbox.addLayout(action_col)
        detail_vbox.addStretch()

        inspector_card.body_layout.addWidget(self._detail_body, 1)
        self._detail_body.hide()
        splitter.addWidget(inspector_card)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)

    def refresh(self) -> None:
        current_ent = str(self._enterprise_combo.currentData() or "")
        self._enterprise_combo.blockSignals(True)
        self._enterprise_combo.clear()
        has_ctx = self._services is not None and self._actor is not None
        self._attach_btn.setEnabled(has_ctx)
        self._export_btn.setEnabled(has_ctx)
        self._archive_btn.setEnabled(has_ctx)
        selected_idx = 0
        if has_ctx and self._services is not None and self._actor is not None:
            try:
                enterprises = self._services.enterprises.list_enterprises(self._actor)
            except AuthorizationError as exc:
                enterprises = []
                self._error_label.setText(f"Permission denied loading enterprises: {exc}")
                self._error_label.show()
            else:
                self._error_label.hide()
            for idx, ent in enumerate(enterprises):
                self._enterprise_combo.addItem(f"{ent.code} - {ent.name}", ent.id)
                if ent.id == current_ent:
                    selected_idx = idx
        if self._enterprise_combo.count() > 0:
            self._enterprise_combo.setCurrentIndex(selected_idx)
        self._enterprise_combo.blockSignals(False)
        self._reload_docs()

    def _reload_docs(self) -> None:
        if self._services is None or self._actor is None:
            self._docs = []
            self._apply_filters()
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str) or not ent_id:
            self._docs = []
            self._apply_filters()
            return
        try:
            self._docs = self._services.enterprises.list_documents(self._actor, ent_id)
            self._error_label.hide()
        except AuthorizationError as exc:
            self._docs = []
            self._error_label.setText(f"Permission denied loading documents: {exc}")
            self._error_label.show()
        self._apply_filters()

    def _apply_filters(self) -> None:
        # Update KPI strip from full enterprise vault records (before search filter).
        total = len(self._docs)
        encrypted_count = sum(1 for d in self._docs if d.encrypted)
        total_bytes = sum(d.size_bytes for d in self._docs)
        self._total_kpi.set_value(str(total))
        self._encrypted_kpi.set_value(
            f"{encrypted_count} / {total}" if total else "0",
            hint="AES-256-GCM confirmed" if total and encrypted_count == total else "Check status column",
        )
        self._encrypted_kpi.set_tone(
            "success" if (total == 0 or encrypted_count == total) else "warning"
        )
        self._storage_kpi.set_value(format_bytes(total_bytes))

        query = self._search_input.text().strip().lower()
        category = str(self._category_combo.currentData() or "all")
        self._filtered_docs = [
            d
            for d in self._docs
            if (category == "all" or _classify_doc_category(d) == category)
            and (
                not query
                or query in d.filename.lower()
                or query in d.mime_type.lower()
                or query in d.sha256.lower()
            )
        ]
        self._render_table()
        self._update_inspector()

    def _render_table(self) -> None:
        if not self._filtered_docs:
            self._table.setRowCount(0)
            self._table.hide()
            self._empty.show()
            return

        self._empty.hide()
        self._table.show()
        self._table.setRowCount(len(self._filtered_docs))
        p = self._palette
        for idx, doc in enumerate(self._filtered_docs):
            self._table.setItem(idx, 0, QTableWidgetItem(doc.filename))
            self._table.setItem(idx, 1, QTableWidgetItem(doc.mime_type))
            size_item = QTableWidgetItem(format_bytes(doc.size_bytes))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(idx, 2, size_item)

            # Column 3 preserves exact "Yes" / "No" text for test compatibility.
            enc_item = QTableWidgetItem("Yes" if doc.encrypted else "No")
            enc_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            enc_color = p.success if doc.encrypted else p.warning
            enc_item.setForeground(QColor(enc_color.hex()))
            self._table.setItem(idx, 3, enc_item)

            sha_item = QTableWidgetItem(doc.sha256[:16] + "...")
            sha_item.setToolTip(doc.sha256)
            self._table.setItem(idx, 4, sha_item)

        if self._table.currentRow() < 0 and self._filtered_docs:
            self._table.selectRow(0)

    def _selected_doc(self) -> DocumentRecord | None:
        row = self._table.currentRow()
        if 0 <= row < len(self._filtered_docs):
            return self._filtered_docs[row]
        return None

    def _update_inspector(self) -> None:
        doc = self._selected_doc()
        has_doc = doc is not None
        self._export_btn.setEnabled(has_doc and self._services is not None)
        self._archive_btn.setEnabled(has_doc and self._services is not None)
        if doc is None:
            self._detail_body.hide()
            self._detail_placeholder.show()
            return

        self._detail_placeholder.hide()
        self._detail_body.show()
        if doc.encrypted:
            self._detail_badge.set_tone("success", "Encrypted at Rest")
        else:
            self._detail_badge.set_tone("warning", "Not Encrypted")
        self._d_filename.setText(doc.filename)
        self._d_mime.setText(doc.mime_type)
        self._d_size.setText(format_bytes(doc.size_bytes))
        self._d_uploaded.setText(format_datetime_human(doc.created_at))
        sha = doc.sha256
        grouped = "\n".join(sha[i : i + 16] for i in range(0, len(sha), 16))
        self._d_sha.setText(grouped if len(sha) > 16 else sha)
        self._d_sha.setToolTip(sha)

    def _attach_file(self) -> None:
        if self._services is None or self._actor is None:
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str) or not ent_id:
            QMessageBox.information(self, "Select Enterprise", "Create or select an enterprise first.")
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
        if self._services is None or self._actor is None:
            return
        doc = self._selected_doc()
        if doc is None:
            return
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
        if self._services is None or self._actor is None:
            return
        doc = self._selected_doc()
        if doc is None:
            return
        reply = QMessageBox.question(
            self,
            "Archive Document",
            f"Archive '{doc.filename}'?\n\n"
            "Archived attachments are removed from the active list while audit metadata is retained.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            self._services.enterprises.archive_document(self._actor, doc.id)
            self._reload_docs()
        except AuthorizationError as exc:
            QMessageBox.warning(self, "Permission Denied", str(exc))
