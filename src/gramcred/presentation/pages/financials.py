"""Financial management page — Calm Precision Fintech ledger, charts, and adjustments.

Preserves all FinancialService business rules, append-only SQLite persistence,
StrEnum QVariant safety, exact integer minor-unit arithmetic, and RBAC checks.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import structlog
from PySide6.QtCore import QDate, QSize, Qt
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gramcred.domain.entities.financial import (
    AccountType,
    FinancialAccount,
    FinancialError,
    Transaction,
    TransactionType,
    minor_to_decimal,
)
from gramcred.domain.entities.identity import AuthorizationError, Permission
from gramcred.infrastructure.database.encrypted_vault import VaultPersistenceError
from gramcred.infrastructure.database.engine import batch_commit_hooks
from gramcred.presentation.design_system.charts import IncomeExpenseBarChart
from gramcred.presentation.design_system.components.data_table import ColumnDef, DataTable
from gramcred.presentation.design_system.components.date_range_picker import DateRangePicker
from gramcred.presentation.design_system.components.page_container import PageContainer
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    KpiCard,
    SectionCard,
    StatusBadge,
)
from gramcred.presentation.design_system.event_bus import (
    AppEventBus,
    TransactionRecorded,
    TransactionReversed,
)
from gramcred.presentation.design_system.formatters import (
    format_currency,
    format_date_human,
    humanize_label,
)
from gramcred.presentation.design_system.icons import svg_icon
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)

logger = structlog.get_logger("gramcred.ui.financials")

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


def _month_label(ym: str) -> str:
    try:
        return date.fromisoformat(f"{ym}-01").strftime("%b %y")
    except ValueError:
        return ym


def _iso_to_qdate(iso_str: str) -> QDate:
    parsed = QDate.fromString(iso_str, Qt.DateFormat.ISODate)
    return parsed if parsed.isValid() else QDate.currentDate()


def _create_native_date_edit(iso_default: str, a11y_name: str) -> QDateEdit:
    edit = QDateEdit(_iso_to_qdate(iso_default))
    edit.setCalendarPopup(True)
    edit.setDisplayFormat("yyyy-MM-dd")
    edit.setMinimumWidth(150)
    edit.setAccessibleName(a11y_name)
    edit.setAccessibleDescription("Date in YYYY-MM-DD format")
    return edit


class _TransactionDialog(QDialog):
    """Dialog for appending a new immutable financial transaction."""

    def __init__(
        self,
        services: AppServices,
        actor: AuthenticatedContext,
        enterprise_id: str,
        account_id: str,
        parent: QWidget | None = None,
        *,
        accounts: list[FinancialAccount] | None = None,
    ) -> None:
        super().__init__(parent)
        self._services = services
        self._actor = actor
        self._enterprise_id = enterprise_id
        self._account_id = account_id
        self.saved_transaction: Transaction | None = None
        self.setWindowTitle("Record Transaction")
        self.setMinimumWidth(470)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        title = QLabel("Record Ledger Entry")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        layout.addWidget(
            Banner(
                "Entries are appended to an immutable ledger. Mistakes are corrected via "
                "linked reversal entries rather than overwriting history.",
                tone="info",
            )
        )

        form = QFormLayout()
        form.setSpacing(SPACING.sm)

        self._account_combo = QComboBox()
        self._account_combo.setAccessibleName("Transaction account")
        acct_list = accounts or []
        if acct_list:
            sel_idx = 0
            for idx, acct in enumerate(acct_list):
                self._account_combo.addItem(f"{acct.name} ({acct.currency})", acct.id)
                if acct.id == account_id:
                    sel_idx = idx
            self._account_combo.setCurrentIndex(sel_idx)
        else:
            self._account_combo.addItem("Selected Account", account_id)
            self._account_combo.setEnabled(False)
        form.addRow("Account *", self._account_combo)

        self._type_combo = QComboBox()
        self._type_combo.setAccessibleName("Transaction type")
        for t in (TransactionType.INCOME, TransactionType.EXPENSE, TransactionType.TRANSFER):
            # Store string value explicitly; PySide6 marshals StrEnum through QVariant as str.
            self._type_combo.addItem(t.value.title(), t.value)
        form.addRow("Type *", self._type_combo)

        self._amount_edit = QLineEdit()
        self._amount_edit.setPlaceholderText("e.g., 1250.50 (strictly positive)")
        self._amount_edit.setAccessibleName("Transaction amount")
        form.addRow("Amount *", self._amount_edit)

        self._date_edit = _create_native_date_edit(date.today().isoformat(), "Transaction date")
        form.addRow("Date *", self._date_edit)

        self._category_edit = QLineEdit()
        self._category_edit.setPlaceholderText("e.g., Milk Sales, Feed, Wages")
        self._category_edit.setAccessibleName("Transaction category")
        form.addRow("Category", self._category_edit)

        self._desc_edit = QLineEdit()
        self._desc_edit.setPlaceholderText("Short description or note")
        self._desc_edit.setAccessibleName("Transaction description")
        form.addRow("Description", self._desc_edit)
        layout.addLayout(form)

        row = QHBoxLayout()
        row.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.setAccessibleName("Cancel transaction")
        cancel_btn.clicked.connect(self.reject)
        row.addWidget(cancel_btn)

        save_btn = QPushButton("Save Entry")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setAccessibleName("Save transaction entry")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save)
        row.addWidget(save_btn)
        layout.addLayout(row)

    def _selected_account_id(self) -> str:
        raw = self._account_combo.currentData()
        return str(raw) if raw else self._account_id

    def _save(self) -> None:
        raw_type = self._type_combo.currentData()
        try:
            tx_type = (
                raw_type
                if isinstance(raw_type, TransactionType)
                else TransactionType(str(raw_type))
            )
            tx = self._services.financials.record_transaction(
                self._actor,
                enterprise_id=self._enterprise_id,
                account_id=self._selected_account_id(),
                tx_type=tx_type,
                amount=self._amount_edit.text(),
                occurred_on=self._date_edit.date().toString(Qt.DateFormat.ISODate),
                category=self._category_edit.text(),
                description=self._desc_edit.text(),
            )
        except (ValueError, FinancialError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Transaction Error", str(exc))
            return
        except VaultPersistenceError as exc:
            logger.exception("financials.record_transaction_persistence_error")
            QMessageBox.critical(
                self,
                "Persistence Error",
                "Could not durably save your transaction to encrypted disk storage.\n\n"
                f"{exc}\n\n"
                "Check available disk space and folder permissions.",
            )
            return
        except sqlite3.Error as exc:
            logger.exception("financials.record_transaction_db_error")
            QMessageBox.critical(
                self,
                "Database Error",
                f"Could not save transaction due to a database error:\n{exc}",
            )
            return
        except Exception:
            logger.exception("financials.record_transaction_unexpected_error")
            QMessageBox.critical(
                self,
                "Transaction Error",
                "An unexpected error occurred while saving the transaction. "
                "Your entered values have been preserved.",
            )
            return

        self.saved_transaction = tx
        self.accept()


class _ReverseTransactionDialog(QDialog):
    """Explicit confirmation dialog for appending a linked reversal entry."""

    def __init__(
        self,
        services: AppServices,
        actor: AuthenticatedContext,
        tx: Transaction,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._services = services
        self._actor = actor
        self._tx = tx
        self.reversal: Transaction | None = None
        self.setWindowTitle("Reverse Transaction")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        title = QLabel("Reverse Ledger Entry")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        layout.addWidget(
            Banner(
                f"This appends an offsetting reversal of "
                f"{format_currency(tx.amount_minor, tx.currency)} linked to entry "
                f"{tx.id[:12]}... Both entries stay preserved for audit integrity, and "
                "the original is excluded from effective KPI totals.",
                tone="warning",
            )
        )

        details = QFormLayout()
        details.setHorizontalSpacing(SPACING.md)
        details.setVerticalSpacing(SPACING.xs)
        details.addRow("Type", QLabel(humanize_label(tx.tx_type.value)))
        details.addRow("Date", QLabel(format_date_human(tx.occurred_on)))
        details.addRow("Amount", QLabel(format_currency(tx.amount_minor, tx.currency)))
        details.addRow("Description", QLabel(tx.description or "\u2014"))
        layout.addLayout(details)

        self._reason_edit = QLineEdit()
        self._reason_edit.setPlaceholderText("Reason for reversal (e.g., Duplicate entry)")
        self._reason_edit.setAccessibleName("Reversal reason")
        reason_form = QFormLayout()
        reason_form.addRow("Reason *", self._reason_edit)
        layout.addLayout(reason_form)

        row = QHBoxLayout()
        row.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.setAccessibleName("Cancel reversal")
        cancel_btn.clicked.connect(self.reject)
        row.addWidget(cancel_btn)

        confirm_btn = QPushButton("Confirm Reversal")
        confirm_btn.setObjectName("PrimaryButton")
        confirm_btn.setAccessibleName("Confirm transaction reversal")
        confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm_btn.clicked.connect(self._confirm)
        row.addWidget(confirm_btn)
        layout.addLayout(row)

    def _confirm(self) -> None:
        reason = self._reason_edit.text().strip()
        if not reason:
            QMessageBox.warning(
                self,
                "Reason Required",
                "Enter a brief reason before reversing this transaction.",
            )
            return
        try:
            rev = self._services.financials.reverse_transaction(
                self._actor,
                self._tx.id,
                reason=reason,
            )
        except (ValueError, FinancialError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Reversal Error", str(exc))
            return
        except (VaultPersistenceError, sqlite3.Error) as exc:
            logger.exception("financials.reverse_transaction_db_error")
            QMessageBox.critical(
                self,
                "Database Error",
                f"Could not save reversal entry:\n{exc}",
            )
            return
        self.reversal = rev
        self.accept()


class _CorrectTransactionDialog(QDialog):
    """Correction workflow dialog (linked reversal + replacement entry)."""

    def __init__(
        self,
        services: AppServices,
        actor: AuthenticatedContext,
        tx: Transaction,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._services = services
        self._actor = actor
        self._tx = tx
        self.reversal: Transaction | None = None
        self.replacement: Transaction | None = None
        self.setWindowTitle("Correct Transaction")
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        title = QLabel("Correct Ledger Entry")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        layout.addWidget(
            Banner(
                f"Correction reverses original entry {tx.id[:12]}... "
                f"({format_currency(tx.amount_minor, tx.currency)}) and appends a new "
                "linked replacement entry. Original history is never overwritten.",
                tone="info",
            )
        )

        form = QFormLayout()
        form.setSpacing(SPACING.sm)

        self._amount_edit = QLineEdit(str(minor_to_decimal(tx.amount_minor)))
        self._amount_edit.setAccessibleName("Corrected amount")
        form.addRow("Corrected Amount *", self._amount_edit)

        self._date_edit = _create_native_date_edit(tx.occurred_on, "Corrected date")
        form.addRow("Corrected Date *", self._date_edit)

        self._category_edit = QLineEdit(tx.category)
        self._category_edit.setAccessibleName("Corrected category")
        form.addRow("Category", self._category_edit)

        self._desc_edit = QLineEdit(tx.description)
        self._desc_edit.setAccessibleName("Corrected description")
        form.addRow("Description", self._desc_edit)

        self._reason_edit = QLineEdit()
        self._reason_edit.setPlaceholderText("Reason (e.g., Invoice amount typo)")
        self._reason_edit.setAccessibleName("Correction reason")
        form.addRow("Reason *", self._reason_edit)
        layout.addLayout(form)

        row = QHBoxLayout()
        row.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.setAccessibleName("Cancel correction")
        cancel_btn.clicked.connect(self.reject)
        row.addWidget(cancel_btn)

        apply_btn = QPushButton("Apply Correction")
        apply_btn.setObjectName("PrimaryButton")
        apply_btn.setAccessibleName("Apply transaction correction")
        apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_btn.clicked.connect(self._apply)
        row.addWidget(apply_btn)
        layout.addLayout(row)

    def _apply(self) -> None:
        reason = self._reason_edit.text().strip()
        if not reason:
            QMessageBox.warning(
                self,
                "Reason Required",
                "Enter a brief reason before applying a correction.",
            )
            return
        try:
            rev, repl = self._services.financials.correct_transaction(
                self._actor,
                self._tx.id,
                new_amount=self._amount_edit.text(),
                new_occurred_on=self._date_edit.date().toString(Qt.DateFormat.ISODate),
                new_category=self._category_edit.text(),
                new_description=self._desc_edit.text(),
                reason=reason,
            )
        except (ValueError, FinancialError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Correction Error", str(exc))
            return
        except (VaultPersistenceError, sqlite3.Error) as exc:
            logger.exception("financials.correct_transaction_db_error")
            QMessageBox.critical(
                self,
                "Database Error",
                f"Could not apply correction:\n{exc}",
            )
            return
        self.reversal = rev
        self.replacement = repl
        self.accept()


class _CsvImportDialog(QDialog):
    """CSV import dialog with live validation preview, status badges, and deduplication."""

    def __init__(
        self,
        services: AppServices,
        actor: AuthenticatedContext,
        enterprise_id: str,
        account_id: str,
        parent: QWidget | None = None,
        *,
        palette: ColorPalette | None = None,
    ) -> None:
        super().__init__(parent)
        self._services = services
        self._actor = actor
        self._enterprise_id = enterprise_id
        self._account_id = account_id
        self._source_name = "manual.csv"
        self._palette: ColorPalette = palette or LIGHT_PALETTE
        self._row_statuses: list[str] = []
        self.setWindowTitle("Import CSV Transactions")
        self.setMinimumSize(720, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.lg, SPACING.lg, SPACING.lg, SPACING.lg)
        layout.setSpacing(SPACING.md)

        title = QLabel("Import Transactions from CSV")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        self._info_banner = Banner(
            "Required columns: date (YYYY-MM-DD), type (income/expense/transfer/...), amount. "
            "Optional: category, description, reference. Only valid, non-duplicate rows are imported.",
            tone="info",
        )
        layout.addWidget(self._info_banner)

        top = QHBoxLayout()
        load_btn = QPushButton("Load CSV File")
        load_btn.setObjectName("SecondaryButton")
        load_btn.clicked.connect(self._load_file)
        top.addWidget(load_btn)
        preview_btn = QPushButton("Preview Validation")
        preview_btn.setObjectName("SecondaryButton")
        preview_btn.clicked.connect(self._run_preview)
        top.addWidget(preview_btn)
        top.addStretch()
        layout.addLayout(top)

        self._csv_edit = QTextEdit()
        self._csv_edit.setPlaceholderText(
            "date,type,amount,category,description,reference\n"
            "2026-12-01,income,1500.00,Milk Sales,Morning batch,REF-01"
        )
        self._csv_edit.setMaximumHeight(120)
        layout.addWidget(self._csv_edit)

        badges_row = QHBoxLayout()
        self._total_badge = StatusBadge("Total: 0", tone="neutral")
        self._valid_badge = StatusBadge("Valid: 0", tone="success")
        self._dup_badge = StatusBadge("Duplicate: 0", tone="warning")
        self._invalid_badge = StatusBadge("Invalid: 0", tone="danger")
        for b in (self._total_badge, self._valid_badge, self._dup_badge, self._invalid_badge):
            badges_row.addWidget(b)
        badges_row.addStretch()
        self._summary_label = QLabel("Paste CSV text or load a file, then click Preview Validation.")
        self._summary_label.setObjectName("MutedLabel")
        badges_row.addWidget(self._summary_label)
        layout.addLayout(badges_row)

        self._preview_table = QTableWidget(0, 6)
        self._preview_table.setHorizontalHeaderLabels(
            ["Row", "Date", "Type", "Status", "Amount", "Validation Message"]
        )
        self._preview_table.verticalHeader().setVisible(False)
        self._preview_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._preview_table.setAlternatingRowColors(True)
        ph = self._preview_table.horizontalHeader()
        ph.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        ph.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        ph.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        ph.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        ph.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        ph.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._preview_table, 1)

        btns = QHBoxLayout()
        btns.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(cancel_btn)
        self._commit_btn = QPushButton("Commit Import")
        self._commit_btn.setObjectName("PrimaryButton")
        self._commit_btn.clicked.connect(self._commit)
        btns.addWidget(self._commit_btn)
        layout.addLayout(btns)

    def _load_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select CSV File", filter="CSV Files (*.csv)")
        if not path:
            return
        src = Path(path)
        self._source_name = src.name
        self._csv_edit.setPlainText(src.read_text(encoding="utf-8"))
        self._run_preview()

    def _run_preview(self) -> None:
        try:
            preview = self._services.financials.preview_csv_import(
                self._actor,
                enterprise_id=self._enterprise_id,
                account_id=self._account_id,
                source_name=self._source_name,
                csv_text=self._csv_edit.toPlainText(),
            )
        except (ValueError, FinancialError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Preview Error", str(exc))
            return

        self._total_badge.setText(f"Total: {preview.total_rows}")
        self._valid_badge.setText(f"Valid: {preview.valid_count}")
        self._dup_badge.setText(f"Duplicate: {preview.duplicate_count}")
        self._invalid_badge.setText(f"Invalid: {preview.invalid_count}")
        self._summary_label.setText(
            f"Total: {preview.total_rows} | Valid: {preview.valid_count} | "
            f"Duplicate: {preview.duplicate_count} | Invalid: {preview.invalid_count}"
        )

        self._row_statuses = []
        self._preview_table.setRowCount(len(preview.rows))
        for idx, row in enumerate(preview.rows):
            self._row_statuses.append(row.status)
            self._preview_table.setItem(idx, 0, QTableWidgetItem(str(row.row_number)))
            self._preview_table.setItem(idx, 1, QTableWidgetItem(row.occurred_on or "-"))
            self._preview_table.setItem(
                idx, 2, QTableWidgetItem(humanize_label(row.tx_type) if row.tx_type else "-")
            )
            st = QTableWidgetItem(row.status.title())
            st.setForeground(QColor(self._status_color_hex(row.status)))
            self._preview_table.setItem(idx, 3, st)
            self._preview_table.setItem(idx, 4, QTableWidgetItem(format_currency(row.amount_minor)))
            self._preview_table.setItem(idx, 5, QTableWidgetItem(row.error or "Ready to import"))

    def _status_color_hex(self, status: str) -> str:
        if status == "valid":
            return self._palette.success.hex()
        if status == "duplicate":
            return self._palette.warning.hex()
        return self._palette.danger.hex()

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._info_banner.apply_theme(palette)
        for badge in (self._total_badge, self._valid_badge, self._dup_badge, self._invalid_badge):
            badge.apply_theme(palette)
        for idx, status in enumerate(self._row_statuses):
            item = self._preview_table.item(idx, 3)
            if item is not None:
                item.setForeground(QColor(self._status_color_hex(status)))

    def _commit(self) -> None:
        try:
            with batch_commit_hooks(self._services.conn):
                job = self._services.financials.commit_csv_import(
                    self._actor,
                    enterprise_id=self._enterprise_id,
                    account_id=self._account_id,
                    source_name=self._source_name,
                    csv_text=self._csv_edit.toPlainText(),
                )
            QMessageBox.information(
                self,
                "Import Complete",
                f"Imported {job.imported_count} row(s) "
                f"({job.duplicate_count} duplicates skipped, {job.invalid_count} invalid).",
            )
            self.accept()
        except (ValueError, FinancialError, AuthorizationError, VaultPersistenceError) as exc:
            QMessageBox.warning(self, "Import Error", str(exc))


class FinancialsPage(QWidget):
    """Enterprise financial summary KPIs, chart, SQL-paginated ledger, and adjustments."""

    _PAGE_SIZE = 250

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._event_bus: AppEventBus | None = None
        self._current_page = 1
        self._accounts: list[FinancialAccount] = []
        self._reversed_by: dict[str, str] = {}
        self._replaced_by: dict[str, str] = {}
        self._selected_tx: Transaction | None = None
        self._palette: ColorPalette = LIGHT_PALETTE
        self._setup_ui()
        self.apply_theme(self._palette)

    def set_event_bus(self, event_bus: AppEventBus | None) -> None:
        """Attach optional AppEventBus to publish mutation invalidation events."""
        self._event_bus = event_bus

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        self._services = services
        self._actor = actor
        self.refresh()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Repaint widgets, chart, badges, and table cells with zero SQL queries."""
        self._palette = palette
        self._page_container.apply_theme(palette)
        self._refresh_btn.setIcon(svg_icon("refresh", palette.text_primary.hex(), size=15))
        self._date_picker.apply_theme(palette)
        self._state_banner.apply_theme(palette)
        self._flow_chart.apply_theme(palette)
        self._table.apply_theme(palette)
        self._sel_status_badge.apply_theme(palette)
        for card in self._kpi_cards.values():
            card.apply_theme(palette)

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._page_container = PageContainer(scrollable=True, spacing=SPACING.md)
        root.addWidget(self._page_container, 1)

        header = PageHeader(
            title="Financials",
            subtitle=(
                "Append-only ledger with exact decimal arithmetic, account and date scoping, "
                "reversal/correction provenance, and validated CSV imports"
            ),
            eyebrow="Financial activity",
        )
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setIconSize(QSize(15, 15))
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.setAccessibleName("Refresh financials")
        self._refresh_btn.clicked.connect(self.refresh)
        header.add_action(self._refresh_btn)

        self._import_btn = QPushButton("Import CSV")
        self._import_btn.setObjectName("SecondaryButton")
        self._import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._import_btn.setAccessibleName("Import CSV transactions")
        self._import_btn.clicked.connect(self._open_csv_dialog)
        header.add_action(self._import_btn)

        self._add_btn = QPushButton("Record Transaction")
        self._add_btn.setObjectName("PrimaryButton")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.setAccessibleName("Record new transaction")
        self._add_btn.clicked.connect(self._open_tx_dialog)
        header.add_action(self._add_btn)
        self._page_container.add_widget(header)

        # Scope & Date Filters Toolbar (Row 1: Enterprise | Account | DateRangePicker)
        scope_card = QFrame()
        scope_card.setObjectName("SectionCard")
        scope_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        scope_layout = QVBoxLayout(scope_card)
        scope_layout.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        scope_layout.setSpacing(SPACING.sm)

        top_filters = QHBoxLayout()
        top_filters.setSpacing(SPACING.sm)

        self._enterprise_combo = QComboBox()
        self._enterprise_combo.setMinimumWidth(220)
        self._enterprise_combo.setAccessibleName("Select enterprise")
        self._enterprise_combo.currentIndexChanged.connect(self._on_enterprise_changed)
        top_filters.addWidget(self._enterprise_combo, 2)

        self._account_combo = QComboBox()
        self._account_combo.setMinimumWidth(160)
        self._account_combo.setAccessibleName("Filter by account")
        self._account_combo.addItem("All Accounts", "")
        self._account_combo.currentIndexChanged.connect(self._on_scope_filter_changed)
        top_filters.addWidget(self._account_combo, 1)

        self._type_filter = QComboBox()
        self._type_filter.setAccessibleName("Filter by transaction type")
        self._type_filter.addItem("All Types", "")
        for t in (
            TransactionType.INCOME,
            TransactionType.EXPENSE,
            TransactionType.TRANSFER,
            TransactionType.RECEIVABLE,
            TransactionType.PAYABLE,
            TransactionType.LOAN_DISBURSEMENT,
            TransactionType.REPAYMENT,
            TransactionType.REVERSAL,
        ):
            self._type_filter.addItem(humanize_label(t.value), t.value)
        self._type_filter.currentIndexChanged.connect(self._apply_table_filters)
        top_filters.addWidget(self._type_filter)

        self._sort_combo = QComboBox()
        self._sort_combo.setAccessibleName("Sort ledger entries")
        self._sort_combo.addItem("Newest First", "newest")
        self._sort_combo.addItem("Oldest First", "oldest")
        self._sort_combo.addItem("Highest Amount", "amount_desc")
        self._sort_combo.addItem("Lowest Amount", "amount_asc")
        self._sort_combo.currentIndexChanged.connect(self._apply_table_filters)
        top_filters.addWidget(self._sort_combo)
        scope_layout.addLayout(top_filters)

        # Row 2: Search | DateRangePicker (never crowds Enterprise title when Custom Range expands)
        ledger_filters = QHBoxLayout()
        ledger_filters.setSpacing(SPACING.sm)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Filter by category, description, or reference...")
        self._search_edit.setAccessibleName("Search ledger entries")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(self._apply_table_filters)
        ledger_filters.addWidget(self._search_edit, 1)

        self._date_picker = DateRangePicker()
        self._date_picker.range_changed.connect(self._on_date_range_changed)
        ledger_filters.addWidget(self._date_picker)
        scope_layout.addLayout(ledger_filters)
        self._page_container.add_widget(scope_card)

        # Authorization / error state banner
        self._state_banner = Banner("", tone="warning")
        self._state_banner.hide()
        self._page_container.add_widget(self._state_banner)

        # 4 Authoritative KPI Cards (exact minor units via FinancialValue)
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._kpi_cards: dict[str, KpiCard] = {
            "income": KpiCard("Total Income", "\u2014", icon_name="trending_up", accent_tone="success"),
            "expense": KpiCard("Total Expenses", "\u2014", icon_name="trending_down", accent_tone="danger"),
            "net": KpiCard("Net Cash Flow", "\u2014", icon_name="wallet", accent_tone="primary"),
            "loans": KpiCard("Outstanding Loans", "\u2014", icon_name="financials", accent_tone="warning"),
        }
        for card in self._kpi_cards.values():
            kpi_row.addWidget(card)
        self._page_container.add_layout(kpi_row)

        # Income vs Expense monthly chart scoped identically to KPIs
        self._chart_card = SectionCard(
            "Income vs. Expenses",
            "Monthly effective totals for the selected enterprise, account, and date range",
        )
        self._flow_chart = IncomeExpenseBarChart()
        self._flow_chart.setMinimumHeight(240)
        self._chart_card.body_layout.addWidget(self._flow_chart)
        self._page_container.add_widget(self._chart_card)

        # Single authoritative summary line (no duplicate count label alongside DataTable pager)
        self._summary_label = QLabel("")
        self._summary_label.setObjectName("MutedLabel")
        self._summary_label.setAccessibleName("Authoritative financial summary")
        self._page_container.add_widget(self._summary_label)

        # Ledger DataTable
        def _type_fg(tx: Transaction, pal: ColorPalette) -> str | None:
            if tx.tx_type == TransactionType.REVERSAL or tx.id in self._reversed_by:
                return pal.text_tertiary.hex()
            if tx.tx_type in {TransactionType.INCOME, TransactionType.LOAN_DISBURSEMENT}:
                return pal.success.hex()
            if tx.tx_type in {TransactionType.EXPENSE, TransactionType.REPAYMENT}:
                return pal.danger.hex()
            return None

        ledger_columns: list[ColumnDef[Transaction]] = [
            ColumnDef(
                key="date",
                header="Date",
                display=lambda tx: format_date_human(tx.occurred_on),
                sort_value=lambda tx: (tx.occurred_on, tx.created_at, tx.id),
            ),
            ColumnDef(
                key="type",
                header="Type",
                display=lambda tx: humanize_label(tx.tx_type.value),
                foreground=_type_fg,
            ),
            ColumnDef(
                key="status",
                header="Status",
                display=self._status_text,
                icon=self._status_icon,
                foreground=self._status_fg,
                tooltip=self._status_tooltip,
            ),
            ColumnDef(key="category", header="Category", display=lambda tx: tx.category or "\u2014"),
            ColumnDef(
                key="description",
                header="Description",
                display=lambda tx: tx.description or "\u2014",
                tooltip=lambda tx: (
                    f"{tx.description or '\u2014'}"
                    + (f" \u00b7 Ref: {tx.reference}" if tx.reference else "")
                ),
                stretch=True,
            ),
            ColumnDef(
                key="amount",
                header="Amount",
                display=lambda tx: format_currency(tx.amount_minor, tx.currency),
                sort_value=lambda tx: tx.amount_minor,
                alignment=Qt.AlignmentFlag.AlignRight,
                foreground=_type_fg,
                tabular_numerals=True,
            ),
        ]
        self._table: DataTable[Transaction] = DataTable(
            ledger_columns,
            empty_icon="financials",
            empty_title="No financial records found",
            empty_message=(
                "No transactions match the active enterprise, account, and date filters. "
                "Record a transaction or import a validated CSV."
            ),
            paginated=True,
            accessible_name="Financial ledger table",
        )
        self._table.setMinimumHeight(260)
        self._table.view.horizontalHeader().setMinimumSectionSize(72)
        self._table.page_requested.connect(self._on_page_requested)
        self._table.selection_changed.connect(self._on_selection_changed)
        self._page_container.add_widget(self._table, 1)

        # Contextual selected-transaction details & RBAC-gated Reversal / Correction actions
        action_card = QFrame()
        action_card.setObjectName("SectionCard")
        action_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        action_row = QHBoxLayout(action_card)
        action_row.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        action_row.setSpacing(SPACING.sm)

        self._sel_status_badge = StatusBadge("No selection", tone="neutral")
        action_row.addWidget(self._sel_status_badge)

        self._sel_summary = QLabel("Select a transaction row to view provenance or record an adjustment.")
        self._sel_summary.setObjectName("SecondaryLabel")
        self._sel_summary.setWordWrap(True)
        action_row.addWidget(self._sel_summary, 1)

        self._reverse_btn = QPushButton("Reverse Entry")
        self._reverse_btn.setObjectName("SecondaryButton")
        self._reverse_btn.setAccessibleName("Reverse selected transaction")
        self._reverse_btn.setEnabled(False)
        self._reverse_btn.clicked.connect(self._on_reverse_clicked)
        action_row.addWidget(self._reverse_btn)

        self._correct_btn = QPushButton("Correct Entry")
        self._correct_btn.setObjectName("SecondaryButton")
        self._correct_btn.setAccessibleName("Correct selected transaction")
        self._correct_btn.setEnabled(False)
        self._correct_btn.clicked.connect(self._on_correct_clicked)
        action_row.addWidget(self._correct_btn)
        self._page_container.add_widget(action_card)

    def _status_text(self, tx: Transaction) -> str:
        if tx.tx_type == TransactionType.REVERSAL:
            return "Reversal"
        if tx.id in self._replaced_by:
            return "Replaced"
        if tx.id in self._reversed_by:
            return "Reversed"
        if tx.metadata.get("replaces_transaction_id"):
            return "Corrected"
        return "Posted"

    def _status_icon(self, tx: Transaction, palette: ColorPalette) -> QIcon:
        status = self._status_text(tx)
        if status == "Reversal":
            return svg_icon("alert", palette.warning.hex(), size=14)
        if status in {"Reversed", "Replaced"}:
            return svg_icon("lock", palette.text_tertiary.hex(), size=14)
        if status == "Corrected":
            return svg_icon("check", palette.info.hex(), size=14)
        return svg_icon("shield_check", palette.success.hex(), size=14)

    def _status_fg(self, tx: Transaction, palette: ColorPalette) -> str:
        status = self._status_text(tx)
        if status == "Reversal":
            return palette.warning.hex()
        if status in {"Reversed", "Replaced"}:
            return palette.text_tertiary.hex()
        if status == "Corrected":
            return palette.info.hex()
        return palette.success.hex()

    def _status_tooltip(self, tx: Transaction) -> str:
        if tx.tx_type == TransactionType.REVERSAL and tx.reversal_of_id:
            return f"Reversal of transaction {tx.reversal_of_id}"
        if tx.id in self._replaced_by:
            return f"Reversed and replaced by correction {self._replaced_by[tx.id]}"
        if tx.id in self._reversed_by:
            return f"Reversed by entry {self._reversed_by[tx.id]}"
        orig_id = tx.metadata.get("replaces_transaction_id")
        if orig_id:
            return f"Replacement correction for transaction {orig_id}"
        return "Posted effective ledger entry"

    def _can_correct(self) -> bool:
        return (
            self._actor is not None
            and Permission.FINANCIAL_CORRECT in self._actor.permissions
        )

    def _can_write(self) -> bool:
        return (
            self._actor is not None
            and Permission.FINANCIAL_WRITE in self._actor.permissions
        )

    def _selected_account_filter(self) -> str | None:
        raw = str(self._account_combo.currentData() or "")
        return raw if raw else None

    def _clear_data(self, *, restricted_msg: str = "", tone: str = "warning") -> None:
        self._reversed_by = {}
        self._replaced_by = {}
        self._selected_tx = None
        for card in self._kpi_cards.values():
            card.set_financial_value(
                None,
                unavailable_text="Restricted" if restricted_msg else "\u2014",
                hint="",
            )
        self._summary_label.setText("")
        self._flow_chart.set_data([], [], [])
        self._table.set_rows([], total_count=0, page=1, page_size=self._PAGE_SIZE)
        self._update_action_bar(None)
        if restricted_msg:
            self._state_banner.set_tone(tone, restricted_msg)
            self._state_banner.show()
        else:
            self._state_banner.hide()

    def refresh(self) -> None:
        self._enterprise_combo.blockSignals(True)
        current_ent = str(self._enterprise_combo.currentData() or "")
        self._enterprise_combo.clear()
        has_ctx = self._services is not None and self._actor is not None
        self._add_btn.setEnabled(has_ctx and self._can_write())
        self._import_btn.setEnabled(has_ctx and self._can_write())

        if not has_ctx or self._services is None or self._actor is None:
            self._enterprise_combo.blockSignals(False)
            self._accounts = []
            self._account_combo.blockSignals(True)
            self._account_combo.clear()
            self._account_combo.addItem("All Accounts", "")
            self._account_combo.setEnabled(False)
            self._account_combo.blockSignals(False)
            self._clear_data()
            return

        try:
            ents = self._services.enterprises.list_enterprises(self._actor, limit=500)
        except AuthorizationError:
            self._enterprise_combo.blockSignals(False)
            self._add_btn.setEnabled(False)
            self._import_btn.setEnabled(False)
            self._clear_data(
                restricted_msg="Enterprise read permission is required to view financials."
            )
            return

        selected_idx = 0
        for idx, ent in enumerate(ents):
            self._enterprise_combo.addItem(f"{ent.code} \u2014 {ent.name}", ent.id)
            if ent.id == current_ent:
                selected_idx = idx
        self._enterprise_combo.setCurrentIndex(selected_idx)
        self._enterprise_combo.blockSignals(False)

        self._reload_accounts()
        self._reload_ledger()

    def _on_enterprise_changed(self) -> None:
        self._current_page = 1
        self._reload_accounts()
        self._reload_ledger()

    def _on_scope_filter_changed(self) -> None:
        self._current_page = 1
        self._reload_ledger()

    def _on_date_range_changed(self, _from_iso: object, _to_iso: object) -> None:
        if self._date_picker.is_valid:
            self._current_page = 1
            self._reload_ledger()

    def _reload_accounts(self) -> None:
        prev_account = str(self._account_combo.currentData() or "")
        self._account_combo.blockSignals(True)
        self._account_combo.clear()
        self._accounts = []
        if self._services is None or self._actor is None:
            self._account_combo.addItem("All Accounts", "")
            self._account_combo.setEnabled(False)
            self._account_combo.blockSignals(False)
            return

        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str) or not ent_id:
            self._account_combo.addItem("No enterprise selected", "")
            self._account_combo.setEnabled(False)
            self._account_combo.blockSignals(False)
            return

        try:
            self._accounts = self._services.financials.list_accounts(self._actor, ent_id)
        except AuthorizationError:
            self._account_combo.addItem("Restricted", "")
            self._account_combo.setEnabled(False)
            self._account_combo.blockSignals(False)
            return

        if not self._accounts:
            self._account_combo.addItem("No accounts yet", "")
            self._account_combo.setEnabled(False)
            self._account_combo.blockSignals(False)
            return

        self._account_combo.setEnabled(True)
        self._account_combo.addItem("All Accounts", "")
        sel_idx = 0
        for idx, acct in enumerate(self._accounts, start=1):
            self._account_combo.addItem(f"{acct.name} ({acct.currency})", acct.id)
            if acct.id == prev_account:
                sel_idx = idx
        self._account_combo.setCurrentIndex(sel_idx)
        self._account_combo.blockSignals(False)

    def _reload_ledger(self, *, reset_page: bool = True) -> None:
        if reset_page:
            self._current_page = 1
        if self._services is None or self._actor is None:
            self._clear_data()
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str) or not ent_id:
            self._clear_data()
            return

        account_id = self._selected_account_filter()
        from_date = self._date_picker.from_date
        to_date = self._date_picker.to_date

        try:
            summary = self._services.financials.get_summary(
                self._actor,
                ent_id,
                account_id=account_id,
                from_date=from_date,
                to_date=to_date,
            )
            buckets = self._services.financials.get_monthly_flows(
                self._actor,
                ent_id,
                account_id=account_id,
                currency=summary.currency,
                from_date=from_date,
                to_date=to_date,
            )
        except AuthorizationError:
            self._clear_data(
                restricted_msg=(
                    "You do not have permission to view financial records for this role."
                )
            )
            return
        except (ValueError, FinancialError, sqlite3.Error) as exc:
            self._clear_data(
                restricted_msg=f"Unable to load financial summary: {exc}",
                tone="danger",
            )
            return

        self._state_banner.hide()
        curr = summary.currency
        self._kpi_cards["income"].set_financial_value(
            summary.total_income_minor, curr, semantic=True, hint=""
        )
        self._kpi_cards["expense"].set_financial_value(
            summary.total_expense_minor, curr, hint=""
        )
        self._kpi_cards["net"].set_tone("success" if summary.net_cash_flow_minor >= 0 else "danger")
        self._kpi_cards["net"].set_financial_value(
            summary.net_cash_flow_minor, curr, semantic=True, hint=""
        )
        self._kpi_cards["loans"].set_financial_value(
            summary.outstanding_loan_minor, curr, hint=""
        )

        scope_bits: list[str] = []
        if account_id is not None:
            acct_name = next((a.name for a in self._accounts if a.id == account_id), "Account")
            scope_bits.append(f"Account: {acct_name}")
        if from_date or to_date:
            scope_bits.append(f"Range: {from_date or 'Start'} to {to_date or 'Today'}")
        scope_prefix = f"{'  |  '.join(scope_bits)}  |  " if scope_bits else ""
        self._summary_label.setText(
            f"{scope_prefix}"
            f"Income: {curr} {minor_to_decimal(summary.total_income_minor):,.2f}  |  "
            f"Expense: {curr} {minor_to_decimal(summary.total_expense_minor):,.2f}  |  "
            f"Net: {curr} {minor_to_decimal(summary.net_cash_flow_minor):,.2f}"
        )

        self._flow_chart.set_data(
            [_month_label(b.period) for b in buckets],
            [b.income_minor for b in buckets],
            [b.expense_minor for b in buckets],
            currency=curr,
        )
        self._load_current_page()

    def _on_page_requested(self, page_number: int) -> None:
        self._current_page = max(1, int(page_number))
        self._load_current_page()

    def _apply_table_filters(self) -> None:
        self._current_page = 1
        self._load_current_page()

    def _load_current_page(self) -> None:
        if self._services is None or self._actor is None:
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str) or not ent_id:
            return

        query = self._search_edit.text().strip()
        type_raw = str(self._type_filter.currentData() or "")
        tx_type = TransactionType(type_raw) if type_raw else None
        sort_key = str(self._sort_combo.currentData() or "newest")
        account_id = self._selected_account_filter()
        from_date = self._date_picker.from_date
        to_date = self._date_picker.to_date

        try:
            page_result = self._services.financials.list_transactions_page(
                self._actor,
                ent_id,
                page=self._current_page,
                page_size=self._PAGE_SIZE,
                account_id=account_id,
                tx_type=tx_type,
                from_date=from_date,
                to_date=to_date,
                search=query,
                sort=sort_key,
            )
            tx_ids = [t.id for t in page_result.items]
            rev_map, repl_map = self._services.financials.get_adjustment_links(
                self._actor,
                ent_id,
                tx_ids,
            )
        except AuthorizationError:
            self._clear_data(
                restricted_msg=(
                    "You do not have permission to view ledger entries for this role."
                )
            )
            return
        except (ValueError, FinancialError, sqlite3.Error) as exc:
            self._reversed_by = {}
            self._replaced_by = {}
            self._table.set_rows([], total_count=0, page=1, page_size=self._PAGE_SIZE)
            self._table.set_error(f"Could not load ledger entries: {exc}")
            self._update_action_bar(None)
            return

        self._reversed_by = rev_map
        self._replaced_by = repl_map
        self._current_page = page_result.page
        self._table.set_rows(
            page_result.items,
            total_count=page_result.total_count,
            page=page_result.page,
            page_size=page_result.page_size,
            is_filtered=page_result.is_filtered,
        )
        # Ensure selection never points at a transaction absent after refresh.
        self._update_action_bar(self._table.selected_row())

    def _on_selection_changed(self, tx: object) -> None:
        self._update_action_bar(tx if isinstance(tx, Transaction) else None)

    def _update_action_bar(self, tx: Transaction | None) -> None:
        self._selected_tx = tx
        if tx is None:
            self._sel_status_badge.set_tone("neutral", "No selection")
            self._sel_summary.setText(
                "Select a transaction row to view provenance or record an adjustment."
            )
            self._reverse_btn.setEnabled(False)
            self._correct_btn.setEnabled(False)
            return

        status = self._status_text(tx)
        tone = {
            "Posted": "success",
            "Corrected": "info",
            "Reversal": "warning",
            "Reversed": "neutral",
            "Replaced": "neutral",
        }.get(status, "neutral")
        self._sel_status_badge.set_tone(tone, status)
        ref_note = f" \u00b7 Ref: {tx.reference}" if tx.reference else ""
        self._sel_summary.setText(
            f"{format_date_human(tx.occurred_on)} \u00b7 {humanize_label(tx.tx_type.value)} \u00b7 "
            f"{format_currency(tx.amount_minor, tx.currency)}{ref_note} \u2014 {self._status_tooltip(tx)}"
        )

        eligible = (
            tx.tx_type != TransactionType.REVERSAL
            and tx.id not in self._reversed_by
            and self._can_correct()
        )
        self._reverse_btn.setEnabled(eligible)
        self._correct_btn.setEnabled(eligible)

    def _resolve_dialog_account(self, ent_id: str) -> str | None:
        """Return active account filter, or prompt creation if enterprise has 0 accounts."""
        if self._services is None or self._actor is None:
            return None
        active = self._selected_account_filter()
        if active is not None and any(a.id == active for a in self._accounts):
            return active
        if self._accounts:
            return self._accounts[0].id
        try:
            acct = self._services.financials.create_account(
                self._actor,
                enterprise_id=ent_id,
                name="Primary Cash",
                account_type=AccountType.CASH,
            )
            self._accounts = [acct]
            self._reload_accounts()
            return acct.id
        except (ValueError, FinancialError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Account Error", str(exc))
            return None

    def _open_tx_dialog(self) -> None:
        if self._services is None or self._actor is None:
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str) or not ent_id:
            return
        account_id = self._resolve_dialog_account(ent_id)
        if account_id is None:
            return
        dlg = _TransactionDialog(
            self._services,
            self._actor,
            ent_id,
            account_id,
            parent=self,
            accounts=self._accounts,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.saved_transaction is not None:
            saved = dlg.saved_transaction
            self._reload_ledger()
            if self._event_bus is not None:
                self._event_bus.publish(TransactionRecorded(ent_id, saved.id))
            QMessageBox.information(
                self,
                "Transaction Saved",
                f"Saved {saved.tx_type.value.title()} entry of "
                f"{saved.currency} {minor_to_decimal(saved.amount_minor):,.2f}.",
            )

    def _open_csv_dialog(self) -> None:
        if self._services is None or self._actor is None:
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str) or not ent_id:
            return
        account_id = self._resolve_dialog_account(ent_id)
        if account_id is None:
            return
        dlg = _CsvImportDialog(
            self._services,
            self._actor,
            ent_id,
            account_id,
            parent=self,
            palette=self._palette,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._reload_ledger()
            if self._event_bus is not None:
                self._event_bus.publish(TransactionRecorded(ent_id, "csv-import"))

    def _on_reverse_clicked(self) -> None:
        if self._services is None or self._actor is None or self._selected_tx is None:
            return
        tx = self._selected_tx
        dlg = _ReverseTransactionDialog(self._services, self._actor, tx, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.reversal is not None:
            rev = dlg.reversal
            self._reload_ledger(reset_page=False)
            if self._event_bus is not None:
                self._event_bus.publish(TransactionReversed(tx.enterprise_id, rev.id))
            QMessageBox.information(
                self,
                "Transaction Reversed",
                f"Recorded reversal entry {rev.id[:12]}... for {format_currency(tx.amount_minor, tx.currency)}.",
            )

    def _on_correct_clicked(self) -> None:
        if self._services is None or self._actor is None or self._selected_tx is None:
            return
        tx = self._selected_tx
        dlg = _CorrectTransactionDialog(self._services, self._actor, tx, parent=self)
        if (
            dlg.exec() == QDialog.DialogCode.Accepted
            and dlg.reversal is not None
            and dlg.replacement is not None
        ):
            rev = dlg.reversal
            repl = dlg.replacement
            self._reload_ledger(reset_page=False)
            if self._event_bus is not None:
                self._event_bus.publish(TransactionReversed(tx.enterprise_id, rev.id))
                self._event_bus.publish(TransactionRecorded(tx.enterprise_id, repl.id))
            QMessageBox.information(
                self,
                "Transaction Corrected",
                f"Reversed original entry and posted replacement "
                f"{format_currency(repl.amount_minor, repl.currency)}.",
            )
