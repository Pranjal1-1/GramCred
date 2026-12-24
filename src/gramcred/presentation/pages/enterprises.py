"""GramCred Enterprises management page — Calm Precision Fintech portfolio view.

Provides portfolio KPI strip, search/status/sector/sort controls, sortable
enterprise table, master-detail inspector panel, and multi-tab create/edit
EnterpriseDialog (Details, Financials, Forecast & Risk, History, Documents).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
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
from gramcred.domain.entities.risk import RiskLevel
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    KpiCard,
    RiskGaugeBar,
    SectionCard,
    StatusBadge,
)
from gramcred.presentation.design_system.formatters import (
    format_bytes,
    format_currency,
    format_date_human,
    format_datetime_human,
    humanize_label,
)
from gramcred.presentation.design_system.icons import svg_icon
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    ColorPalette,
)

if TYPE_CHECKING:
    from gramcred.application.enterprise_service import EnterpriseService
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class EnterpriseDialog(QDialog):
    """Create/Edit dialog with Details, Financials, Risk/Forecast, History, and Docs tabs."""

    def __init__(
        self,
        service: EnterpriseService,
        actor: AuthenticatedContext,
        enterprise: Enterprise | None = None,
        *,
        app_services: AppServices | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._actor = actor
        self._enterprise = enterprise
        self._app_services = app_services
        self.setWindowTitle(
            f"Enterprise Details — {enterprise.code}" if enterprise else "New Enterprise"
        )
        self.setMinimumSize(680, 520)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.lg, SPACING.lg, SPACING.lg, SPACING.lg)
        layout.setSpacing(SPACING.md)

        tabs = QTabWidget()
        tabs.addTab(self._build_details_tab(), "Details")
        if self._enterprise is not None:
            if self._app_services is not None:
                tabs.addTab(self._build_financials_tab(self._enterprise), "Financials")
                tabs.addTab(self._build_intelligence_tab(self._enterprise), "Forecast & Risk")
            tabs.addTab(self._build_history_tab(self._enterprise), "History")
            tabs.addTab(self._build_documents_tab(self._enterprise), "Documents")
        layout.addWidget(tabs, 1)

        buttons = QHBoxLayout()
        if self._enterprise is not None:
            action_text = (
                "Restore Enterprise"
                if self._enterprise.status == EnterpriseStatus.ARCHIVED
                else "Archive Enterprise"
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
        self._notes_edit.setMaximumHeight(88)
        form.addRow("Notes", self._notes_edit)
        return panel

    def _build_financials_tab(self, enterprise: Enterprise) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING.sm, SPACING.sm, SPACING.sm, SPACING.sm)
        layout.setSpacing(SPACING.sm)
        assert self._app_services is not None

        try:
            summary = self._app_services.financials.get_summary(self._actor, enterprise.id)
            txs = self._app_services.financials.list_transactions(
                self._actor, enterprise.id, limit=25
            )
        except AuthorizationError:
            msg = QLabel("You do not have permission to view financial records.")
            msg.setObjectName("SecondaryLabel")
            layout.addWidget(msg)
            return panel

        kpi_row = QHBoxLayout()
        kpi_row.addWidget(
            KpiCard("Income", format_currency(summary.total_income_minor, summary.currency), accent_tone="success")
        )
        kpi_row.addWidget(
            KpiCard("Expenses", format_currency(summary.total_expense_minor, summary.currency), accent_tone="danger")
        )
        kpi_row.addWidget(
            KpiCard("Net Cash Flow", format_currency(summary.net_cash_flow_minor, summary.currency))
        )
        layout.addLayout(kpi_row)

        table = QTableWidget(len(txs), 4)
        table.setHorizontalHeaderLabels(["Date", "Type", "Category", "Amount"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setAlternatingRowColors(True)
        for idx, tx in enumerate(txs):
            table.setItem(idx, 0, QTableWidgetItem(format_date_human(tx.occurred_on)))
            table.setItem(idx, 1, QTableWidgetItem(humanize_label(tx.tx_type.value)))
            table.setItem(idx, 2, QTableWidgetItem(tx.category or "-"))
            table.setItem(idx, 3, QTableWidgetItem(format_currency(tx.amount_minor, tx.currency)))
        layout.addWidget(table, 1)
        return panel

    def _build_intelligence_tab(self, enterprise: Enterprise) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING.sm, SPACING.sm, SPACING.sm, SPACING.sm)
        layout.setSpacing(SPACING.md)
        assert self._app_services is not None

        # Risk section
        risk_card = SectionCard("Latest Risk Assessment")
        try:
            risks = self._app_services.risk.list_assessments(self._actor, enterprise.id, limit=1)
        except AuthorizationError:
            risks = []
        if risks:
            r = risks[0]
            gauge = RiskGaugeBar()
            gauge.set_score(r.score, r.level.value)
            risk_card.body_layout.addWidget(gauge)
            risk_card.body_layout.addWidget(
                QLabel(
                    f"Level: {r.level.value.upper()} · Assessed {format_datetime_human(r.created_at)} · "
                    f"{len(r.factors)} factor(s) triggered"
                )
            )
        else:
            lbl = QLabel("No risk assessment recorded yet.")
            lbl.setObjectName("MutedLabel")
            risk_card.body_layout.addWidget(lbl)
        layout.addWidget(risk_card)

        # Forecast section
        fcst_card = SectionCard("Latest Cash-Flow Forecast")
        try:
            runs = self._app_services.forecasting.list_runs(self._actor, enterprise.id, limit=1)
        except AuthorizationError:
            runs = []
        if runs:
            run = runs[0]
            fcst_card.body_layout.addWidget(
                QLabel(
                    f"Model: {run.model_name} v{run.model_version} · "
                    f"{run.horizon_months}-month horizon · {format_datetime_human(run.created_at)}"
                )
            )
            for pt in run.points:
                fcst_card.body_layout.addWidget(
                    QLabel(
                        f"• {pt.period}: {format_currency(pt.point_estimate_minor)} "
                        f"({format_currency(pt.lower_bound_minor)} to "
                        f"{format_currency(pt.upper_bound_minor)})"
                    )
                )
        else:
            lbl = QLabel("No forecast run recorded yet.")
            lbl.setObjectName("MutedLabel")
            fcst_card.body_layout.addWidget(lbl)
        layout.addWidget(fcst_card)
        layout.addStretch()
        return panel

    def _build_history_tab(self, enterprise: Enterprise) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING.sm, SPACING.sm, SPACING.sm, SPACING.sm)

        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["Version", "Change", "Summary", "Timestamp"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setAlternatingRowColors(True)

        revisions = self._service.get_history(self._actor, enterprise.id)
        table.setRowCount(len(revisions))
        for row_idx, rev in enumerate(revisions):
            table.setItem(row_idx, 0, QTableWidgetItem(f"v{rev.version}"))
            table.setItem(row_idx, 1, QTableWidgetItem(rev.change_type.value.title()))
            table.setItem(row_idx, 2, QTableWidgetItem(rev.summary))
            table.setItem(row_idx, 3, QTableWidgetItem(format_datetime_human(rev.created_at)))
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
        table.setHorizontalHeaderLabels(["Filename", "Type", "Size", "Encrypted"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setAlternatingRowColors(True)
        for row_idx, doc in enumerate(docs):
            table.setItem(row_idx, 0, QTableWidgetItem(doc.filename))
            table.setItem(row_idx, 1, QTableWidgetItem(doc.mime_type))
            table.setItem(row_idx, 2, QTableWidgetItem(format_bytes(doc.size_bytes)))
            table.setItem(row_idx, 3, QTableWidgetItem("Encrypted" if doc.encrypted else "Plain"))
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
    """Enterprise portfolio directory with KPI strip, filters, table, and detail inspector."""

    def __init__(
        self,
        service: EnterpriseService | None = None,
        actor: AuthenticatedContext | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._app_services: AppServices | None = None
        self._actor = actor
        self._rows: list[Enterprise] = []
        self._selected_enterprise: Enterprise | None = None
        self._palette: ColorPalette = LIGHT_PALETTE
        self._setup_ui()
        self.apply_theme(self._palette)
        self.refresh()

    def set_context(
        self,
        service: EnterpriseService,
        actor: AuthenticatedContext,
        *,
        app_services: AppServices | None = None,
    ) -> None:
        self._service = service
        self._actor = actor
        self._app_services = app_services
        self.refresh()

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._empty_state.apply_theme(palette)
        self._refresh_btn.setIcon(svg_icon("refresh", palette.text_primary.hex(), size=15))
        for card in self._kpi_cards.values():
            card.apply_theme(palette)
        self._risk_gauge.apply_theme(palette)
        if self._rows:
            self.refresh()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        header = PageHeader(
            title="Enterprises",
            subtitle="Manage micro-enterprise profiles, financial summaries, risk bands, and documents",
        )
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setIconSize(QSize(15, 15))
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(self.refresh)
        header.add_action(self._refresh_btn)

        self._new_btn = QPushButton("New Enterprise")
        self._new_btn.setObjectName("PrimaryButton")
        self._new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_btn.clicked.connect(self._open_create_dialog)
        header.add_action(self._new_btn)
        layout.addWidget(header)

        # Portfolio KPI strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._kpi_cards: dict[str, KpiCard] = {
            "total": KpiCard("Total Enterprises", "0", icon_name="enterprises", accent_tone="primary"),
            "active": KpiCard("Active", "0", icon_name="check", accent_tone="success"),
            "inactive": KpiCard("Inactive / Archived", "0", icon_name="lock", accent_tone="warning"),
            "high_risk": KpiCard("High Risk", "-", icon_name="risk", accent_tone="danger"),
        }
        for card in self._kpi_cards.values():
            kpi_row.addWidget(card)
        layout.addLayout(kpi_row)

        # Filter & sort bar
        filter_card = QFrame()
        filter_card.setObjectName("SectionCard")
        filter_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        filter_row = QHBoxLayout(filter_card)
        filter_row.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        filter_row.setSpacing(SPACING.sm)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search by name, code, village, sector, or owner...")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(self.refresh)
        filter_row.addWidget(self._search_edit, 2)

        self._status_filter = QComboBox()
        self._status_filter.addItem("All Statuses", "")
        self._status_filter.addItem("Active", EnterpriseStatus.ACTIVE.value)
        self._status_filter.addItem("Inactive", EnterpriseStatus.INACTIVE.value)
        self._status_filter.addItem("Archived", EnterpriseStatus.ARCHIVED.value)
        self._status_filter.currentIndexChanged.connect(self.refresh)
        filter_row.addWidget(self._status_filter)

        self._sector_filter = QComboBox()
        self._sector_filter.addItem("All Sectors", "")
        self._sector_filter.currentIndexChanged.connect(self.refresh)
        filter_row.addWidget(self._sector_filter)

        self._sort_combo = QComboBox()
        self._sort_combo.addItem("Sort: Name (A-Z)", "name")
        self._sort_combo.addItem("Sort: Code", "code")
        self._sort_combo.addItem("Sort: Newest", "newest")
        self._sort_combo.addItem("Sort: Status", "status")
        self._sort_combo.currentIndexChanged.connect(self.refresh)
        filter_row.addWidget(self._sort_combo)
        layout.addWidget(filter_card)

        # Empty state
        self._empty_state = EmptyState(
            icon_char="enterprises",
            title="No enterprises yet",
            message=(
                "Create your first enterprise profile to track financials, forecasts, "
                "risk assessments, revision history, and encrypted documents."
            ),
            action_label="New Enterprise",
        )
        self._empty_state.action_requested.connect(self._open_create_dialog)
        layout.addWidget(self._empty_state, 1)

        # Master-detail splitter: Directory Table | Inspector Panel
        self._splitter = QSplitter(Qt.Orientation.Horizontal)

        self._table = QTableWidget(0, 7)
        self._table.setHorizontalHeaderLabels(
            ["Code", "Name", "Sector", "Location", "Status", "Net Cash Flow", "Risk"]
        )
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setAlternatingRowColors(True)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col in (2, 3, 4, 5, 6):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self._table.currentCellChanged.connect(lambda row, _c, _pr, _pc: self._update_inspector(row))
        self._table.cellDoubleClicked.connect(self._open_edit_dialog)
        self._splitter.addWidget(self._table)

        # Right Detail Inspector
        self._inspector = SectionCard("Enterprise Details", "Select a row to inspect")
        self._inspector.setMinimumWidth(290)
        self._insp_header = QHBoxLayout()
        self._insp_name = QLabel("No selection")
        self._insp_name.setObjectName("SectionTitle")
        self._insp_name.setWordWrap(True)
        self._insp_header.addWidget(self._insp_name, 1)
        self._insp_status = StatusBadge("-", tone="neutral")
        self._insp_header.addWidget(self._insp_status)
        self._inspector.body_layout.addLayout(self._insp_header)

        self._insp_meta = QLabel("")
        self._insp_meta.setObjectName("SecondaryLabel")
        self._insp_meta.setWordWrap(True)
        self._inspector.body_layout.addWidget(self._insp_meta)

        self._insp_fin = QLabel("")
        self._insp_fin.setObjectName("SecondaryLabel")
        self._insp_fin.setWordWrap(True)
        self._inspector.body_layout.addWidget(self._insp_fin)

        self._risk_gauge = RiskGaugeBar()
        self._risk_gauge.hide()
        self._inspector.body_layout.addWidget(self._risk_gauge)

        self._insp_forecast = QLabel("")
        self._insp_forecast.setObjectName("MutedLabel")
        self._insp_forecast.setWordWrap(True)
        self._inspector.body_layout.addWidget(self._insp_forecast)

        self._inspector.body_layout.addStretch()

        btn_row = QHBoxLayout()
        self._edit_btn = QPushButton("View / Edit")
        self._edit_btn.setObjectName("PrimaryButton")
        self._edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._edit_btn.setEnabled(False)
        self._edit_btn.clicked.connect(self._edit_selected)
        btn_row.addWidget(self._edit_btn, 1)
        self._inspector.body_layout.addLayout(btn_row)

        self._splitter.addWidget(self._inspector)
        self._splitter.setStretchFactor(0, 3)
        self._splitter.setStretchFactor(1, 1)
        layout.addWidget(self._splitter, 1)

    def refresh(self) -> None:
        has_context = self._service is not None and self._actor is not None
        self._new_btn.setEnabled(has_context)
        self._search_edit.setEnabled(has_context)
        self._status_filter.setEnabled(has_context)
        self._sector_filter.setEnabled(has_context)
        self._sort_combo.setEnabled(has_context)

        if not has_context or self._service is None or self._actor is None:
            self._rows = []
            self._table.setRowCount(0)
            self._splitter.hide()
            self._empty_state.show()
            return

        # Load unfiltered portfolio for accurate KPI strip and sector dropdown
        try:
            all_ents = self._service.list_enterprises(self._actor, limit=500)
        except AuthorizationError:
            all_ents = []

        sectors = sorted({e.sector.strip() for e in all_ents if e.sector.strip()})
        prev_sector = str(self._sector_filter.currentData() or "")
        self._sector_filter.blockSignals(True)
        self._sector_filter.clear()
        self._sector_filter.addItem("All Sectors", "")
        sel_idx = 0
        for idx, sec in enumerate(sectors, start=1):
            self._sector_filter.addItem(sec, sec)
            if sec == prev_sector:
                sel_idx = idx
        self._sector_filter.setCurrentIndex(sel_idx)
        self._sector_filter.blockSignals(False)

        active_count = sum(1 for e in all_ents if e.status == EnterpriseStatus.ACTIVE)
        inactive_count = len(all_ents) - active_count
        high_risk_count = 0
        risk_by_ent: dict[str, tuple[str, int, str]] = {}
        net_by_ent: dict[str, tuple[int, str]] = {}

        if self._app_services is not None:
            for e in all_ents:
                try:
                    summ = self._app_services.financials.get_summary(self._actor, e.id)
                    net_by_ent[e.id] = (summ.net_cash_flow_minor, summ.currency)
                except AuthorizationError:
                    pass
                try:
                    assessments = self._app_services.risk.list_assessments(self._actor, e.id, limit=1)
                    if assessments:
                        lvl = assessments[0].level
                        risk_by_ent[e.id] = (lvl.value, assessments[0].score, lvl.value.title())
                        if lvl == RiskLevel.HIGH:
                            high_risk_count += 1
                except AuthorizationError:
                    pass

        self._kpi_cards["total"].set_value(str(len(all_ents)))
        self._kpi_cards["active"].set_value(str(active_count))
        self._kpi_cards["inactive"].set_value(str(inactive_count))
        self._kpi_cards["high_risk"].set_value(
            str(high_risk_count) if self._app_services is not None else "-"
        )

        # Apply active filters
        search_text = self._search_edit.text().strip() or None
        raw_status = str(self._status_filter.currentData() or "")
        status = EnterpriseStatus(raw_status) if raw_status else None
        sector_filter = str(self._sector_filter.currentData() or "") or None
        sort_key = str(self._sort_combo.currentData() or "name")

        try:
            rows = self._service.list_enterprises(
                self._actor,
                search=search_text,
                status=status,
                sector=sector_filter,
            )
        except AuthorizationError:
            rows = []

        if sort_key == "code":
            rows.sort(key=lambda e: e.code)
        elif sort_key == "newest":
            rows.sort(key=lambda e: e.created_at, reverse=True)
        elif sort_key == "status":
            rows.sort(key=lambda e: (e.status.value, e.name.lower()))
        else:
            rows.sort(key=lambda e: e.name.lower())

        self._rows = rows
        if not self._rows:
            self._table.setRowCount(0)
            self._splitter.hide()
            self._empty_state.show()
            self._edit_btn.setEnabled(False)
            return

        self._empty_state.hide()
        self._splitter.show()
        self._table.setRowCount(len(self._rows))
        p = self._palette

        for row_idx, ent in enumerate(self._rows):
            location = ", ".join(part for part in (ent.district, ent.state) if part) or "-"
            self._table.setItem(row_idx, 0, QTableWidgetItem(ent.code))
            self._table.setItem(row_idx, 1, QTableWidgetItem(ent.name))
            self._table.setItem(row_idx, 2, QTableWidgetItem(ent.sector or "-"))
            self._table.setItem(row_idx, 3, QTableWidgetItem(location))

            status_item = QTableWidgetItem(ent.status.value.title())
            if ent.status == EnterpriseStatus.ACTIVE:
                status_item.setForeground(QColor(p.success.hex()))
            elif ent.status == EnterpriseStatus.ARCHIVED:
                status_item.setForeground(QColor(p.text_tertiary.hex()))
            else:
                status_item.setForeground(QColor(p.warning.hex()))
            self._table.setItem(row_idx, 4, status_item)

            if ent.id in net_by_ent:
                net_minor, curr = net_by_ent[ent.id]
                net_item = QTableWidgetItem(format_currency(net_minor, curr))
                net_item.setForeground(QColor(p.success.hex() if net_minor >= 0 else p.danger.hex()))
            else:
                net_item = QTableWidgetItem("-")
            net_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(row_idx, 5, net_item)

            if ent.id in risk_by_ent:
                lvl_key, score, label = risk_by_ent[ent.id]
                risk_item = QTableWidgetItem(f"{label} ({score})")
                risk_color = {
                    "high": p.risk_high.hex(),
                    "medium": p.risk_medium.hex(),
                }.get(lvl_key, p.risk_low.hex())
                risk_item.setForeground(QColor(risk_color))
            else:
                risk_item = QTableWidgetItem("-")
            self._table.setItem(row_idx, 6, risk_item)

        self._table.selectRow(0)
        self._update_inspector(0)

    def _update_inspector(self, row: int) -> None:
        if row < 0 or row >= len(self._rows):
            self._selected_enterprise = None
            self._edit_btn.setEnabled(False)
            self._insp_name.setText("No selection")
            self._insp_meta.setText("")
            self._insp_fin.setText("")
            self._insp_forecast.setText("")
            self._risk_gauge.hide()
            return

        ent = self._rows[row]
        self._selected_enterprise = ent
        self._edit_btn.setEnabled(True)
        self._insp_name.setText(f"{ent.name}")
        tone = (
            "success"
            if ent.status == EnterpriseStatus.ACTIVE
            else "neutral"
            if ent.status == EnterpriseStatus.ARCHIVED
            else "warning"
        )
        self._insp_status.set_tone(tone, ent.status.value.title())

        loc = ", ".join(p for p in (ent.village, ent.district, ent.state, ent.country) if p) or "-"
        self._insp_meta.setText(
            f"Code: {ent.code} · v{ent.version}\n"
            f"Sector: {ent.sector or '-'}\n"
            f"Owner: {ent.owner_name or '-'}\n"
            f"Location: {loc}\n"
            f"Updated: {format_datetime_human(ent.updated_at)}"
        )

        if self._app_services is not None and self._actor is not None:
            try:
                summ = self._app_services.financials.get_summary(self._actor, ent.id)
                self._insp_fin.setText(
                    f"Income: {format_currency(summ.total_income_minor, summ.currency)}\n"
                    f"Expenses: {format_currency(summ.total_expense_minor, summ.currency)}\n"
                    f"Net Cash Flow: {format_currency(summ.net_cash_flow_minor, summ.currency)}\n"
                    f"Outstanding Loans: {format_currency(summ.outstanding_loan_minor, summ.currency)}"
                )
            except AuthorizationError:
                self._insp_fin.setText("Financial summary restricted.")

            try:
                risks = self._app_services.risk.list_assessments(self._actor, ent.id, limit=1)
                if risks:
                    self._risk_gauge.set_score(risks[0].score, risks[0].level.value)
                    self._risk_gauge.show()
                else:
                    self._risk_gauge.hide()
            except AuthorizationError:
                self._risk_gauge.hide()

            try:
                runs = self._app_services.forecasting.list_runs(self._actor, ent.id, limit=1)
                if runs:
                    self._insp_forecast.setText(
                        f"Latest forecast: {runs[0].horizon_months}m horizon "
                        f"({format_datetime_human(runs[0].created_at, include_time=False)})"
                    )
                else:
                    self._insp_forecast.setText("No forecast run recorded yet.")
            except AuthorizationError:
                self._insp_forecast.setText("")
        else:
            self._insp_fin.setText("")
            self._risk_gauge.hide()
            self._insp_forecast.setText("")

    def _edit_selected(self) -> None:
        if self._selected_enterprise is None:
            return
        row = self._table.currentRow()
        self._open_edit_dialog(row, 0)

    def _open_create_dialog(self) -> None:
        if self._service is None or self._actor is None:
            return
        dialog = EnterpriseDialog(
            self._service,
            self._actor,
            app_services=self._app_services,
            parent=self,
        )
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
            app_services=self._app_services,
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
