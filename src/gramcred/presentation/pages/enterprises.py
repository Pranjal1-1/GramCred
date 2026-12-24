"""GramCred Enterprises management page.

Provides search, status filtering, table view, empty state, and a detail/editor
dialog covering create/edit, revision history, and document metadata foundation.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gramcred.domain.entities.enterprise import (
    Enterprise,
    EnterpriseError,
    EnterpriseStatus,
)
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.tokens import SPACING

if TYPE_CHECKING:
    from gramcred.application.enterprise_service import EnterpriseService
    from gramcred.domain.entities.identity import AuthenticatedContext


class EnterpriseDialog(QDialog):
    """Create/Edit dialog with immutable revision history and documents tabs."""

    def __init__(
        self,
        service: EnterpriseService,
        actor: AuthenticatedContext,
        enterprise: Enterprise | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._actor = actor
        self._enterprise = enterprise
        self.setWindowTitle(
            f"Edit Enterprise — {enterprise.code}" if enterprise else "New Enterprise"
        )
        self.setMinimumSize(620, 480)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.lg, SPACING.lg, SPACING.lg, SPACING.lg)
        layout.setSpacing(SPACING.md)

        tabs = QTabWidget()
        tabs.addTab(self._build_details_tab(), "Details")
        if self._enterprise is not None:
            tabs.addTab(self._build_history_tab(self._enterprise), "History")
            tabs.addTab(self._build_documents_tab(self._enterprise), "Documents")
        layout.addWidget(tabs, 1)

        buttons = QHBoxLayout()
        if self._enterprise is not None:
            action_text = (
                "Restore"
                if self._enterprise.status == EnterpriseStatus.ARCHIVED
                else "Archive"
            )
            archive_btn = QPushButton(action_text)
            archive_btn.setObjectName("SecondaryButton")
            archive_btn.clicked.connect(self._toggle_archive)
            buttons.addWidget(archive_btn)

        buttons.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        save_btn = QPushButton("Save Enterprise")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._save)
        buttons.addWidget(save_btn)

        layout.addLayout(buttons)

    def _build_details_tab(self) -> QWidget:
        panel = QWidget()
        form = QFormLayout(panel)
        form.setContentsMargins(SPACING.base, SPACING.base, SPACING.base, SPACING.base)
        form.setSpacing(SPACING.sm)

        ent = self._enterprise
        self._code_edit = QLineEdit(ent.code if ent else "")
        self._code_edit.setPlaceholderText("e.g., ENT-001")
        self._code_edit.setEnabled(ent is None)
        form.addRow("Code *", self._code_edit)

        self._name_edit = QLineEdit(ent.name if ent else "")
        self._name_edit.setPlaceholderText("Enterprise name")
        form.addRow("Name *", self._name_edit)

        self._sector_edit = QLineEdit(ent.sector if ent else "")
        self._sector_edit.setPlaceholderText("e.g., Dairy, Poultry, Handloom")
        form.addRow("Sector", self._sector_edit)

        self._owner_edit = QLineEdit(ent.owner_name if ent else "")
        form.addRow("Owner Name", self._owner_edit)

        self._phone_edit = QLineEdit(ent.phone if ent else "")
        form.addRow("Phone", self._phone_edit)

        self._village_edit = QLineEdit(ent.village if ent else "")
        form.addRow("Village", self._village_edit)

        self._district_edit = QLineEdit(ent.district if ent else "")
        form.addRow("District", self._district_edit)

        self._state_edit = QLineEdit(ent.state if ent else "")
        form.addRow("State", self._state_edit)

        self._notes_edit = QTextEdit(ent.notes if ent else "")
        self._notes_edit.setMaximumHeight(90)
        form.addRow("Notes", self._notes_edit)

        return panel

    def _build_history_tab(self, enterprise: Enterprise) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING.sm, SPACING.sm, SPACING.sm, SPACING.sm)

        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["Version", "Change", "Summary", "Timestamp (UTC)"])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setAlternatingRowColors(True)

        revisions = self._service.get_history(self._actor, enterprise.id)
        table.setRowCount(len(revisions))
        for row_idx, rev in enumerate(revisions):
            table.setItem(row_idx, 0, QTableWidgetItem(f"v{rev.version}"))
            table.setItem(row_idx, 1, QTableWidgetItem(rev.change_type.value.title()))
            table.setItem(row_idx, 2, QTableWidgetItem(rev.summary))
            table.setItem(row_idx, 3, QTableWidgetItem(rev.created_at))

        layout.addWidget(table)
        return panel

    def _build_documents_tab(self, enterprise: Enterprise) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING.sm, SPACING.sm, SPACING.sm, SPACING.sm)

        docs = self._service.list_documents(self._actor, enterprise.id)
        if not docs:
            hint = QLabel("No documents attached to this enterprise yet.")
            hint.setObjectName("SecondaryLabel")
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(hint)
            return panel

        table = QTableWidget(len(docs), 4)
        table.setHorizontalHeaderLabels(["Filename", "Type", "Size (bytes)", "Encrypted"])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setAlternatingRowColors(True)

        for row_idx, doc in enumerate(docs):
            table.setItem(row_idx, 0, QTableWidgetItem(doc.filename))
            table.setItem(row_idx, 1, QTableWidgetItem(doc.mime_type))
            table.setItem(row_idx, 2, QTableWidgetItem(str(doc.size_bytes)))
            table.setItem(row_idx, 3, QTableWidgetItem("Yes" if doc.encrypted else "No"))

        layout.addWidget(table)
        return panel

    def _save(self) -> None:
        try:
            if self._enterprise is None:
                self._service.create_enterprise(
                    self._actor,
                    code=self._code_edit.text(),
                    name=self._name_edit.text(),
                    sector=self._sector_edit.text(),
                    owner_name=self._owner_edit.text(),
                    phone=self._phone_edit.text(),
                    village=self._village_edit.text(),
                    district=self._district_edit.text(),
                    state=self._state_edit.text(),
                    notes=self._notes_edit.toPlainText(),
                )
            else:
                self._service.update_enterprise(
                    self._actor,
                    self._enterprise.id,
                    expected_version=self._enterprise.version,
                    name=self._name_edit.text(),
                    sector=self._sector_edit.text(),
                    owner_name=self._owner_edit.text(),
                    phone=self._phone_edit.text(),
                    village=self._village_edit.text(),
                    district=self._district_edit.text(),
                    state=self._state_edit.text(),
                    notes=self._notes_edit.toPlainText(),
                    summary="Updated via Enterprises page",
                )
        except (ValueError, EnterpriseError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Enterprise Error", str(exc))
            return
        self.accept()

    def _toggle_archive(self) -> None:
        if self._enterprise is None:
            return
        try:
            if self._enterprise.status == EnterpriseStatus.ARCHIVED:
                self._service.restore_enterprise(self._actor, self._enterprise.id)
            else:
                self._service.archive_enterprise(self._actor, self._enterprise.id)
        except (EnterpriseError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Enterprise Error", str(exc))
            return
        self.accept()


class EnterprisesPage(QWidget):
    """Enterprise directory page with search, status filter, and CRUD dialogs."""

    def __init__(
        self,
        service: EnterpriseService | None = None,
        actor: AuthenticatedContext | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._actor = actor
        self._rows: list[Enterprise] = []
        self._setup_ui()
        self.refresh()

    def set_context(
        self,
        service: EnterpriseService,
        actor: AuthenticatedContext,
    ) -> None:
        """Bind an authenticated application service context and reload."""
        self._service = service
        self._actor = actor
        self.refresh()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        header = PageHeader(
            title="Enterprises",
            subtitle="Manage rural micro-enterprise profiles, history, and documents",
        )
        self._new_btn = QPushButton("New Enterprise")
        self._new_btn.setObjectName("PrimaryButton")
        self._new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_btn.clicked.connect(self._open_create_dialog)
        header.add_action(self._new_btn)
        layout.addWidget(header)

        # Search and status filter bar
        filter_row = QHBoxLayout()
        filter_row.setSpacing(SPACING.sm)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search by name, code, village, or owner...")
        self._search_edit.textChanged.connect(self.refresh)
        filter_row.addWidget(self._search_edit, 1)

        self._status_filter = QComboBox()
        self._status_filter.addItem("All Statuses", None)
        self._status_filter.addItem("Active", EnterpriseStatus.ACTIVE)
        self._status_filter.addItem("Inactive", EnterpriseStatus.INACTIVE)
        self._status_filter.addItem("Archived", EnterpriseStatus.ARCHIVED)
        self._status_filter.currentIndexChanged.connect(self.refresh)
        filter_row.addWidget(self._status_filter)

        layout.addLayout(filter_row)

        # Empty state
        self._empty_state = EmptyState(
            icon_char="\u2616",
            title="No enterprises yet",
            message=(
                "Create your first enterprise profile to start tracking revisions, "
                "officer assignments, and attached documents."
            ),
            action_label="New Enterprise",
        )
        self._empty_state.action_requested.connect(self._open_create_dialog)
        layout.addWidget(self._empty_state, 1)

        # Directory table
        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(
            ["Code", "Name", "Sector", "Location", "Status", "Version"]
        )
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setAlternatingRowColors(True)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.cellDoubleClicked.connect(self._open_edit_dialog)
        layout.addWidget(self._table, 1)

    def refresh(self) -> None:
        """Reload enterprise rows from the application service."""
        has_context = self._service is not None and self._actor is not None
        self._new_btn.setEnabled(has_context)
        self._search_edit.setEnabled(has_context)
        self._status_filter.setEnabled(has_context)

        if not has_context or self._service is None or self._actor is None:
            self._rows = []
            self._table.setRowCount(0)
            self._table.hide()
            self._empty_state.show()
            return

        search_text = self._search_edit.text().strip() or None
        status_value = self._status_filter.currentData()
        status = status_value if isinstance(status_value, EnterpriseStatus) else None

        try:
            self._rows = self._service.list_enterprises(
                self._actor,
                search=search_text,
                status=status,
            )
        except AuthorizationError:
            self._rows = []

        if not self._rows:
            self._table.setRowCount(0)
            self._table.hide()
            self._empty_state.show()
            return

        self._empty_state.hide()
        self._table.show()
        self._table.setRowCount(len(self._rows))
        for row_idx, ent in enumerate(self._rows):
            location = ", ".join(part for part in (ent.district, ent.state) if part) or "-"
            self._table.setItem(row_idx, 0, QTableWidgetItem(ent.code))
            self._table.setItem(row_idx, 1, QTableWidgetItem(ent.name))
            self._table.setItem(row_idx, 2, QTableWidgetItem(ent.sector or "-"))
            self._table.setItem(row_idx, 3, QTableWidgetItem(location))
            self._table.setItem(row_idx, 4, QTableWidgetItem(ent.status.value.title()))
            self._table.setItem(row_idx, 5, QTableWidgetItem(f"v{ent.version}"))

    def _open_create_dialog(self) -> None:
        if self._service is None or self._actor is None:
            return
        dialog = EnterpriseDialog(self._service, self._actor, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def _open_edit_dialog(self, row: int, _column: int) -> None:
        if self._service is None or self._actor is None:
            return
        if row < 0 or row >= len(self._rows):
            return
        dialog = EnterpriseDialog(
            self._service,
            self._actor,
            enterprise=self._rows[row],
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
