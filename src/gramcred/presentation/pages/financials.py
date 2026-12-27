"""Financial management page — Calm Precision Fintech ledger, KPIs, and import workflow.

Preserves all FinancialService business rules, append-only SQLite persistence,
StrEnum QVariant safety, and Save Entry error-preservation semantics.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import structlog
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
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
    FinancialError,
    Transaction,
    TransactionType,
    minor_to_decimal,
)
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.infrastructure.database.encrypted_vault import VaultPersistenceError
from gramcred.infrastructure.database.engine import batch_commit_hooks
from gramcred.presentation.design_system.components.data_table import ColumnDef, DataTable
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    KpiCard,
    StatusBadge,
)
from gramcred.presentation.design_system.event_bus import AppEventBus, TransactionRecorded
from gramcred.presentation.design_system.formatters import (
    format_currency,
    format_date_human,
    humanize_label,
)
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)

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
        self.setMinimumWidth(460)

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

        self._type_combo = QComboBox()
        for t in (TransactionType.INCOME, TransactionType.EXPENSE, TransactionType.TRANSFER):
            # Store string value explicitly; PySide6 marshals StrEnum through QVariant as str.
            self._type_combo.addItem(t.value.title(), t.value)
        form.addRow("Type *", self._type_combo)

        self._amount_edit = QLineEdit()
        self._amount_edit.setPlaceholderText("e.g., 1250.50 (strictly positive)")
        form.addRow("Amount *", self._amount_edit)

        self._date_edit = QLineEdit(date.today().isoformat())
        self._date_edit.setPlaceholderText("YYYY-MM-DD")
        form.addRow("Date (YYYY-MM-DD) *", self._date_edit)

        self._category_edit = QLineEdit()
        self._category_edit.setPlaceholderText("e.g., Milk Sales, Feed, Wages")
        form.addRow("Category", self._category_edit)

        self._desc_edit = QLineEdit()
        self._desc_edit.setPlaceholderText("Short description or note")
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
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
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
    """Enterprise financial summary KPIs, SQL-paginated DataTable ledger, and CSV import."""

    _PAGE_SIZE = 250

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._event_bus: AppEventBus | None = None
        self._current_page = 1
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
        self._palette = palette
        self._table.apply_theme(palette)
        for card in self._kpi_cards.values():
            card.apply_theme(palette)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        header = PageHeader(
            title="Financials",
            subtitle="Append-only ledger with exact decimal arithmetic, filtering, and validated CSV imports",
        )
        self._import_btn = QPushButton("Import CSV")
        self._import_btn.setObjectName("SecondaryButton")
        self._import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._import_btn.clicked.connect(self._open_csv_dialog)
        header.add_action(self._import_btn)

        self._add_btn = QPushButton("Record Transaction")
        self._add_btn.setObjectName("PrimaryButton")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.clicked.connect(self._open_tx_dialog)
        header.add_action(self._add_btn)
        layout.addWidget(header)

        # 4 KPI Summary Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._kpi_cards: dict[str, KpiCard] = {
            "income": KpiCard("Total Income", "-", icon_name="trending_up", accent_tone="success"),
            "expense": KpiCard("Total Expenses", "-", icon_name="trending_down", accent_tone="danger"),
            "net": KpiCard("Net Cash Flow", "-", icon_name="wallet", accent_tone="primary"),
            "loans": KpiCard("Outstanding Loans", "-", icon_name="financials", accent_tone="warning"),
        }
        for card in self._kpi_cards.values():
            kpi_row.addWidget(card)
        layout.addLayout(kpi_row)

        # Enterprise + Ledger Filters Toolbar
        filter_card = QFrame()
        filter_card.setObjectName("SectionCard")
        filter_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        filter_row = QHBoxLayout(filter_card)
        filter_row.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        filter_row.setSpacing(SPACING.sm)

        self._enterprise_combo = QComboBox()
        self._enterprise_combo.setMinimumWidth(270)
        self._enterprise_combo.currentIndexChanged.connect(self._reload_ledger)
        filter_row.addWidget(self._enterprise_combo, 2)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Filter by category, description, or reference...")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(self._apply_table_filters)
        filter_row.addWidget(self._search_edit, 2)

        self._type_filter = QComboBox()
        self._type_filter.addItem("All Types", "")
        for t in (
            TransactionType.INCOME,
            TransactionType.EXPENSE,
            TransactionType.TRANSFER,
            TransactionType.RECEIVABLE,
            TransactionType.PAYABLE,
            TransactionType.LOAN_DISBURSEMENT,
            TransactionType.REPAYMENT,
        ):
            self._type_filter.addItem(humanize_label(t.value), t.value)
        self._type_filter.currentIndexChanged.connect(self._apply_table_filters)
        filter_row.addWidget(self._type_filter)

        self._sort_combo = QComboBox()
        self._sort_combo.addItem("Newest First", "newest")
        self._sort_combo.addItem("Oldest First", "oldest")
        self._sort_combo.addItem("Highest Amount", "amount_desc")
        self._sort_combo.addItem("Lowest Amount", "amount_asc")
        self._sort_combo.currentIndexChanged.connect(self._apply_table_filters)
        filter_row.addWidget(self._sort_combo)
        layout.addWidget(filter_card)

        # Compact text summary line (preserved for test compatibility & accessibility)
        meta_row = QHBoxLayout()
        self._summary_label = QLabel("")
        self._summary_label.setObjectName("MutedLabel")
        meta_row.addWidget(self._summary_label)
        meta_row.addStretch()
        self._count_label = QLabel("")
        self._count_label.setObjectName("MutedLabel")
        meta_row.addWidget(self._count_label)
        layout.addLayout(meta_row)

        def _type_fg(tx: Transaction, pal: ColorPalette) -> str | None:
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
            ColumnDef(key="category", header="Category", display=lambda tx: tx.category or "-"),
            ColumnDef(
                key="description",
                header="Description",
                display=lambda tx: tx.description or "-",
                stretch=True,
            ),
            ColumnDef(key="reference", header="Reference", display=lambda tx: tx.reference or "-"),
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
            empty_title="No financial records yet",
            empty_message="Select an enterprise and record transactions or import a validated CSV to build the immutable ledger.",
            paginated=True,
            accessible_name="Financial ledger table",
        )
        self._table.page_requested.connect(self._on_page_requested)
        layout.addWidget(self._table, 1)

    def refresh(self) -> None:
        self._enterprise_combo.blockSignals(True)
        current_ent = str(self._enterprise_combo.currentData() or "")
        self._enterprise_combo.clear()
        has_ctx = self._services is not None and self._actor is not None
        self._add_btn.setEnabled(has_ctx)
        self._import_btn.setEnabled(has_ctx)
        if has_ctx and self._services is not None and self._actor is not None:
            selected_idx = 0
            for idx, ent in enumerate(self._services.enterprises.list_enterprises(self._actor)):
                self._enterprise_combo.addItem(f"{ent.code} — {ent.name}", ent.id)
                if ent.id == current_ent:
                    selected_idx = idx
            self._enterprise_combo.setCurrentIndex(selected_idx)
        self._enterprise_combo.blockSignals(False)
        self._reload_ledger()

    def _reload_ledger(self, *, reset_page: bool = True) -> None:
        if reset_page:
            self._current_page = 1
        if self._services is None or self._actor is None:
            self._table.set_rows([], total_count=0, page=1, page_size=self._PAGE_SIZE)
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            self._summary_label.setText("")
            self._count_label.setText("")
            for card in self._kpi_cards.values():
                card.set_value("-")
            self._table.set_rows([], total_count=0, page=1, page_size=self._PAGE_SIZE)
            return

        summary = self._services.financials.get_summary(self._actor, ent_id)
        curr = summary.currency
        self._kpi_cards["income"].set_value(format_currency(summary.total_income_minor, curr))
        self._kpi_cards["expense"].set_value(format_currency(summary.total_expense_minor, curr))
        self._kpi_cards["net"].set_tone("success" if summary.net_cash_flow_minor >= 0 else "danger")
        self._kpi_cards["net"].set_value(format_currency(summary.net_cash_flow_minor, curr))
        self._kpi_cards["loans"].set_value(format_currency(summary.outstanding_loan_minor, curr))

        self._summary_label.setText(
            f"Income: {curr} {minor_to_decimal(summary.total_income_minor):,.2f}  |  "
            f"Expense: {curr} {minor_to_decimal(summary.total_expense_minor):,.2f}  |  "
            f"Net: {curr} {minor_to_decimal(summary.net_cash_flow_minor):,.2f}"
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
        if not isinstance(ent_id, str):
            return

        query = self._search_edit.text().strip()
        type_raw = str(self._type_filter.currentData() or "")
        tx_type = TransactionType(type_raw) if type_raw else None
        sort_key = str(self._sort_combo.currentData() or "newest")

        try:
            page_result = self._services.financials.list_transactions_page(
                self._actor,
                ent_id,
                page=self._current_page,
                page_size=self._PAGE_SIZE,
                search=query,
                tx_type=tx_type,
                sort=sort_key,
            )
        except (ValueError, FinancialError, AuthorizationError) as exc:
            self._table.set_error(f"Could not load ledger entries: {exc}")
            return

        self._current_page = page_result.page
        self._table.set_rows(
            page_result.items,
            total_count=page_result.total_count,
            page=page_result.page,
            page_size=page_result.page_size,
            is_filtered=page_result.is_filtered,
        )
        if page_result.total_count > 0:
            suffix = " (filtered)" if page_result.is_filtered else ""
            self._count_label.setText(
                f"Showing {page_result.start_index}-{page_result.end_index} "
                f"of {page_result.total_count} ledger entries{suffix}"
            )
        else:
            self._count_label.setText("0 ledger entries" if page_result.is_filtered else "")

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
