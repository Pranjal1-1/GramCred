"""Financial management page: accounts, append-only ledger, and CSV import."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import structlog
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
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
    FinancialError,
    Transaction,
    TransactionType,
    minor_to_decimal,
)
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.formatters import format_currency
from gramcred.presentation.design_system.tokens import SPACING

logger = structlog.get_logger("gramcred.ui.financials")

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class _TransactionDialog(QDialog):
    """Dialog for appending a new immutable financial transaction."""

    def __init__(
        self,
        services: AppServices,
        actor: AuthenticatedContext,
        enterprise_id: str,
        account_id: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._services = services
        self._actor = actor
        self._enterprise_id = enterprise_id
        self._account_id = account_id
        self.saved_transaction: Transaction | None = None
        self.setWindowTitle("Record Transaction")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self._type_combo = QComboBox()
        for t in (TransactionType.INCOME, TransactionType.EXPENSE, TransactionType.TRANSFER):
            # Store string value explicitly; PySide6 marshals StrEnum through QVariant as str.
            self._type_combo.addItem(t.value.title(), t.value)
        form.addRow("Type", self._type_combo)

        self._amount_edit = QLineEdit()
        self._amount_edit.setPlaceholderText("e.g., 1250.50")
        form.addRow("Amount *", self._amount_edit)

        self._date_edit = QLineEdit(date.today().isoformat())
        form.addRow("Date (YYYY-MM-DD)", self._date_edit)

        self._category_edit = QLineEdit()
        form.addRow("Category", self._category_edit)

        self._desc_edit = QLineEdit()
        form.addRow("Description", self._desc_edit)
        layout.addLayout(form)

        row = QHBoxLayout()
        row.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.clicked.connect(self.reject)
        row.addWidget(cancel_btn)
        save_btn = QPushButton("Save Entry")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._save)
        row.addWidget(save_btn)
        layout.addLayout(row)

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
                account_id=self._account_id,
                tx_type=tx_type,
                amount=self._amount_edit.text(),
                occurred_on=self._date_edit.text(),
                category=self._category_edit.text(),
                description=self._desc_edit.text(),
            )
        except (ValueError, FinancialError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Transaction Error", str(exc))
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


class _CsvImportDialog(QDialog):
    """CSV import dialog with live validation preview and deduplication."""

    def __init__(
        self,
        services: AppServices,
        actor: AuthenticatedContext,
        enterprise_id: str,
        account_id: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._services = services
        self._actor = actor
        self._enterprise_id = enterprise_id
        self._account_id = account_id
        self._source_name = "manual.csv"
        self.setWindowTitle("Import CSV Transactions")
        self.setMinimumSize(640, 480)

        layout = QVBoxLayout(self)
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
        self._csv_edit.setPlaceholderText("date,type,amount,category,description,reference\n...")
        self._csv_edit.setMaximumHeight(130)
        layout.addWidget(self._csv_edit)

        self._summary_label = QLabel("Paste CSV text or load a file, then click Preview Validation.")
        self._summary_label.setObjectName("SecondaryLabel")
        layout.addWidget(self._summary_label)

        self._preview_table = QTableWidget(0, 4)
        self._preview_table.setHorizontalHeaderLabels(["Row", "Status", "Amount", "Error"])
        self._preview_table.verticalHeader().setVisible(False)
        self._preview_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._preview_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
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

        self._summary_label.setText(
            f"Total: {preview.total_rows} | Valid: {preview.valid_count} | "
            f"Duplicate: {preview.duplicate_count} | Invalid: {preview.invalid_count}"
        )
        self._preview_table.setRowCount(len(preview.rows))
        for idx, row in enumerate(preview.rows):
            self._preview_table.setItem(idx, 0, QTableWidgetItem(str(row.row_number)))
            self._preview_table.setItem(idx, 1, QTableWidgetItem(row.status))
            self._preview_table.setItem(idx, 2, QTableWidgetItem(format_currency(row.amount_minor)))
            self._preview_table.setItem(idx, 3, QTableWidgetItem(row.error or "-"))

    def _commit(self) -> None:
        try:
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
                f"({job.duplicate_count} duplicates, {job.invalid_count} invalid).",
            )
            self.accept()
        except (ValueError, FinancialError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Import Error", str(exc))


class FinancialsPage(QWidget):
    """Enterprise financial summary and immutable ledger table."""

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
            title="Financials",
            subtitle="Append-only ledger with exact decimal arithmetic",
        )
        self._add_btn = QPushButton("Record Transaction")
        self._add_btn.setObjectName("PrimaryButton")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.clicked.connect(self._open_tx_dialog)
        header.add_action(self._add_btn)

        self._import_btn = QPushButton("Import CSV")
        self._import_btn.setObjectName("SecondaryButton")
        self._import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._import_btn.clicked.connect(self._open_csv_dialog)
        header.add_action(self._import_btn)
        layout.addWidget(header)

        selector_row = QHBoxLayout()
        selector_row.addWidget(QLabel("Enterprise:"))
        self._enterprise_combo = QComboBox()
        self._enterprise_combo.currentIndexChanged.connect(self._reload_ledger)
        selector_row.addWidget(self._enterprise_combo, 1)
        self._summary_label = QLabel("")
        self._summary_label.setObjectName("SecondaryLabel")
        selector_row.addWidget(self._summary_label)
        layout.addLayout(selector_row)

        self._empty = EmptyState(
            icon_char="\u00a4",
            title="No financial records yet",
            message="Create an enterprise and record transactions to build the immutable ledger.",
        )
        layout.addWidget(self._empty, 1)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["Date", "Type", "Category", "Description", "Amount"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.setAlternatingRowColors(True)
        layout.addWidget(self._table, 1)

    def refresh(self) -> None:
        self._enterprise_combo.blockSignals(True)
        self._enterprise_combo.clear()
        has_ctx = self._services is not None and self._actor is not None
        self._add_btn.setEnabled(has_ctx)
        self._import_btn.setEnabled(has_ctx)
        if has_ctx and self._services is not None and self._actor is not None:
            for ent in self._services.enterprises.list_enterprises(self._actor):
                self._enterprise_combo.addItem(f"{ent.code} — {ent.name}", ent.id)
        self._enterprise_combo.blockSignals(False)
        self._reload_ledger()

    def _reload_ledger(self) -> None:
        if self._services is None or self._actor is None:
            self._table.hide()
            self._empty.show()
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            self._summary_label.setText("")
            self._table.hide()
            self._empty.show()
            return

        summary = self._services.financials.get_summary(self._actor, ent_id)
        self._summary_label.setText(
            f"Income: {summary.currency} {minor_to_decimal(summary.total_income_minor):,.2f}  |  "
            f"Expense: {summary.currency} {minor_to_decimal(summary.total_expense_minor):,.2f}  |  "
            f"Net: {summary.currency} {minor_to_decimal(summary.net_cash_flow_minor):,.2f}"
        )

        txs = self._services.financials.list_transactions(self._actor, ent_id, limit=200)
        if not txs:
            self._table.setRowCount(0)
            self._table.hide()
            self._empty.show()
            return

        self._empty.hide()
        self._table.show()
        self._table.setRowCount(len(txs))
        for idx, tx in enumerate(txs):
            self._table.setItem(idx, 0, QTableWidgetItem(tx.occurred_on))
            self._table.setItem(idx, 1, QTableWidgetItem(tx.tx_type.value.title()))
            self._table.setItem(idx, 2, QTableWidgetItem(tx.category or "-"))
            self._table.setItem(idx, 3, QTableWidgetItem(tx.description or "-"))
            self._table.setItem(
                idx,
                4,
                QTableWidgetItem(f"{tx.currency} {minor_to_decimal(tx.amount_minor):,.2f}"),
            )

    def _open_tx_dialog(self) -> None:
        if self._services is None or self._actor is None:
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            return
        accounts = self._services.financials.list_accounts(self._actor, ent_id)
        if not accounts:
            acct = self._services.financials.create_account(
                self._actor,
                enterprise_id=ent_id,
                name="Primary Cash",
                account_type=AccountType.CASH,
            )
            account_id = acct.id
        else:
            account_id = accounts[0].id
        dlg = _TransactionDialog(self._services, self._actor, ent_id, account_id, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.saved_transaction is not None:
            saved = dlg.saved_transaction
            self._reload_ledger()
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
        if not isinstance(ent_id, str):
            return
        accounts = self._services.financials.list_accounts(self._actor, ent_id)
        if not accounts:
            acct = self._services.financials.create_account(
                self._actor,
                enterprise_id=ent_id,
                name="Primary Cash",
                account_type=AccountType.CASH,
            )
            account_id = acct.id
        else:
            account_id = accounts[0].id
        dlg = _CsvImportDialog(self._services, self._actor, ent_id, account_id, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._reload_ledger()
