"""GramCred Enterprises management page — Calm Precision Fintech portfolio view.

Provides SQL-paginated portfolio directory, batched KPI strip and inspector caches
(zero N+1 queries, zero SQL on row selection or theme toggle), grayscale-safe
status/risk indicators, archive confirmation, and multi-tab EnterpriseDialog.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, Signal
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
    QScrollArea,
    QSizePolicy,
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
from gramcred.domain.entities.risk import RiskAssessment, RiskLevel
from gramcred.presentation.design_system.components.data_table import ColumnDef, DataTable
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.financial_value import FinancialValue
from gramcred.presentation.design_system.components.page_container import PageContainer
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.risk_badge import RiskBadge
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    KpiCard,
    RiskGaugeBar,
    SectionCard,
    StatusBadge,
)
from gramcred.presentation.design_system.event_bus import (
    AppEventBus,
    EnterpriseCreated,
    EnterpriseUpdated,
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
    from PySide6.QtGui import QIcon

    from gramcred.application.enterprise_service import EnterpriseService
    from gramcred.domain.entities.financial import FinancialSummary
    from gramcred.domain.entities.forecasting import ForecastRunMeta
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices

_DEFAULT_PAGE_SIZE = 50


def _status_icon(ent: Enterprise, palette: ColorPalette) -> QIcon:
    if ent.status == EnterpriseStatus.ACTIVE:
        return svg_icon("check", palette.success.hex(), size=14)
    if ent.status == EnterpriseStatus.ARCHIVED:
        return svg_icon("lock", palette.text_tertiary.hex(), size=14)
    return svg_icon("info", palette.warning.hex(), size=14)


def _status_fg(ent: Enterprise, palette: ColorPalette) -> str:
    if ent.status == EnterpriseStatus.ACTIVE:
        return palette.success.hex()
    if ent.status == EnterpriseStatus.ARCHIVED:
        return palette.text_tertiary.hex()
    return palette.warning.hex()


def _risk_icon_for_level(level: RiskLevel | None, palette: ColorPalette) -> QIcon:
    if level == RiskLevel.HIGH:
        return svg_icon("risk", palette.risk_high.hex(), size=14)
    if level == RiskLevel.MEDIUM:
        return svg_icon("alert", palette.risk_medium.hex(), size=14)
    if level == RiskLevel.LOW:
        return svg_icon("shield_check", palette.risk_low.hex(), size=14)
    return svg_icon("info", palette.text_secondary.hex(), size=14)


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
        self.saved_enterprise: Enterprise | None = None
        self.change_kind: str | None = None  # "created" | "updated"
        self.setWindowTitle(
            f"Enterprise Details \u2014 {enterprise.code}" if enterprise else "New Enterprise"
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
            is_archived = self._enterprise.status == EnterpriseStatus.ARCHIVED
            action_text = "Restore Enterprise" if is_archived else "Archive Enterprise"
            archive_btn = QPushButton(action_text)
            archive_btn.setObjectName("SecondaryButton")
            archive_btn.setAccessibleName(action_text)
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
        self._code_edit.setAccessibleName("Enterprise code")
        form.addRow("Code *", self._code_edit)

        self._name_edit = QLineEdit(ent.name if ent else "")
        self._name_edit.setPlaceholderText("Enterprise name")
        self._name_edit.setAccessibleName("Enterprise name")
        form.addRow("Name *", self._name_edit)

        self._sector_edit = QLineEdit(ent.sector if ent else "")
        self._sector_edit.setPlaceholderText("e.g., Dairy, Poultry, Handloom")
        self._sector_edit.setAccessibleName("Sector")
        form.addRow("Sector", self._sector_edit)

        self._owner_edit = QLineEdit(ent.owner_name if ent else "")
        self._owner_edit.setAccessibleName("Owner name")
        form.addRow("Owner Name", self._owner_edit)

        self._phone_edit = QLineEdit(ent.phone if ent else "")
        self._phone_edit.setAccessibleName("Phone number")
        form.addRow("Phone", self._phone_edit)

        self._village_edit = QLineEdit(ent.village if ent else "")
        self._village_edit.setAccessibleName("Village")
        form.addRow("Village", self._village_edit)

        self._district_edit = QLineEdit(ent.district if ent else "")
        self._district_edit.setAccessibleName("District")
        form.addRow("District", self._district_edit)

        self._state_edit = QLineEdit(ent.state if ent else "")
        self._state_edit.setAccessibleName("State")
        form.addRow("State", self._state_edit)

        self._notes_edit = QTextEdit(ent.notes if ent else "")
        self._notes_edit.setMaximumHeight(88)
        self._notes_edit.setAccessibleName("Notes")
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
        inc_card = KpiCard("Income", "\u2014", accent_tone="success")
        inc_card.set_financial_value(summary.total_income_minor, summary.currency, semantic=True)
        exp_card = KpiCard("Expenses", "\u2014", accent_tone="danger")
        exp_card.set_financial_value(summary.total_expense_minor, summary.currency)
        net_card = KpiCard("Net Cash Flow", "\u2014")
        net_card.set_financial_value(summary.net_cash_flow_minor, summary.currency, semantic=True)
        kpi_row.addWidget(inc_card)
        kpi_row.addWidget(exp_card)
        kpi_row.addWidget(net_card)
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
            table.setItem(idx, 2, QTableWidgetItem(tx.category or "\u2014"))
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
                    f"Level: {r.level.value.upper()} \u00b7 Assessed "
                    f"{format_datetime_human(r.created_at)} \u00b7 "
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
                    f"Model: {run.model_name} v{run.model_version} \u00b7 "
                    f"{run.horizon_months}-month horizon \u00b7 {format_datetime_human(run.created_at)}"
                )
            )
            for pt in run.points:
                fcst_card.body_layout.addWidget(
                    QLabel(
                        f"\u2022 {pt.period}: {format_currency(pt.point_estimate_minor)} "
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
                saved = self._service.create_enterprise(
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
                self.change_kind = "created"
            else:
                saved = self._service.update_enterprise(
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
                self.change_kind = "updated"
        except (ValueError, EnterpriseError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Enterprise Error", str(exc))
            return
        self.saved_enterprise = saved
        self.accept()

    def _toggle_archive(self) -> None:
        if self._enterprise is None:
            return
        is_archived = self._enterprise.status == EnterpriseStatus.ARCHIVED
        if not is_archived:
            reply = QMessageBox.question(
                self,
                "Confirm Archive",
                f"Archive '{self._enterprise.name}' ({self._enterprise.code})?\n\n"
                "Historical transactions, revisions, and documents remain preserved "
                "and the enterprise can be restored at any time.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        try:
            if is_archived:
                saved = self._service.restore_enterprise(self._actor, self._enterprise.id)
            else:
                saved = self._service.archive_enterprise(self._actor, self._enterprise.id)
        except (EnterpriseError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Enterprise Error", str(exc))
            return
        self.saved_enterprise = saved
        self.change_kind = "updated"
        self.accept()


class EnterprisesPage(QWidget):
    """Enterprise portfolio directory with SQL pagination, batched caches, and inspector."""

    navigate_requested = Signal(str)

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
        self._event_bus: AppEventBus | None = None
        self._rows: list[Enterprise] = []
        self._summaries: dict[str, FinancialSummary] = {}
        self._latest_risks: dict[str, RiskAssessment] = {}
        self._latest_forecasts: dict[str, ForecastRunMeta] = {}
        self._can_read_financials = False
        self._can_read_risk = False
        self._can_read_forecasts = False
        self._currency = "INR"
        self._page = 1
        self._page_size = _DEFAULT_PAGE_SIZE
        self._selected_enterprise: Enterprise | None = None
        self._palette: ColorPalette = LIGHT_PALETTE
        self._setup_ui()
        self.apply_theme(self._palette)
        self.refresh()

    def set_event_bus(self, event_bus: AppEventBus | None) -> None:
        """Attach optional AppEventBus to emit authoritative enterprise mutation events."""
        self._event_bus = event_bus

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
        self._page = 1
        self.refresh()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Repaint UI components, icons, badges, and table cells with zero SQL queries."""
        self._palette = palette
        self._page_container.apply_theme(palette)
        self._empty_state.apply_theme(palette)
        self._state_banner.apply_theme(palette)
        self._refresh_btn.setIcon(svg_icon("refresh", palette.text_primary.hex(), size=15))
        for card in self._kpi_cards.values():
            card.apply_theme(palette)
        self._table.apply_theme(palette)
        self._insp_status.apply_theme(palette)
        self._insp_risk_badge.apply_theme(palette)
        self._risk_gauge.apply_theme(palette)
        for val in self._insp_fin_values.values():
            val.apply_theme(palette)

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._page_container = PageContainer(scrollable=False, spacing=SPACING.md)
        root.addWidget(self._page_container, 1)

        header = PageHeader(
            title="Enterprises",
            subtitle="Manage micro-enterprise profiles, financial summaries, risk bands, and documents",
            eyebrow="Portfolio",
        )
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setIconSize(QSize(15, 15))
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.setAccessibleName("Refresh enterprises")
        self._refresh_btn.clicked.connect(self.refresh)
        header.add_action(self._refresh_btn)

        self._new_btn = QPushButton("New Enterprise")
        self._new_btn.setObjectName("PrimaryButton")
        self._new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_btn.setAccessibleName("Create new enterprise")
        self._new_btn.clicked.connect(self._open_create_dialog)
        header.add_action(self._new_btn)
        self._page_container.add_widget(header)

        # Portfolio KPI strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._kpi_cards: dict[str, KpiCard] = {
            "total": KpiCard("Total Enterprises", "0", icon_name="enterprises", accent_tone="primary"),
            "active": KpiCard("Active", "0", icon_name="check", accent_tone="success"),
            "inactive": KpiCard("Inactive / Archived", "0", icon_name="lock", accent_tone="warning"),
            "high_risk": KpiCard("High Risk", "\u2014", icon_name="risk", accent_tone="danger"),
        }
        for card in self._kpi_cards.values():
            kpi_row.addWidget(card)
        self._page_container.add_layout(kpi_row)

        # Filter & sort bar
        filter_card = QFrame()
        filter_card.setObjectName("SectionCard")
        filter_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        filter_row = QHBoxLayout(filter_card)
        filter_row.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        filter_row.setSpacing(SPACING.sm)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search by name, code, village, district, or owner...")
        self._search_edit.setAccessibleName("Search enterprises")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(self._on_filter_changed)
        filter_row.addWidget(self._search_edit, 2)

        self._status_filter = QComboBox()
        self._status_filter.setAccessibleName("Filter by status")
        self._status_filter.addItem("All Statuses", "")
        self._status_filter.addItem("Active", EnterpriseStatus.ACTIVE.value)
        self._status_filter.addItem("Inactive", EnterpriseStatus.INACTIVE.value)
        self._status_filter.addItem("Archived", EnterpriseStatus.ARCHIVED.value)
        self._status_filter.currentIndexChanged.connect(self._on_filter_changed)
        filter_row.addWidget(self._status_filter)

        self._sector_filter = QComboBox()
        self._sector_filter.setAccessibleName("Filter by sector")
        self._sector_filter.addItem("All Sectors", "")
        self._sector_filter.currentIndexChanged.connect(self._on_filter_changed)
        filter_row.addWidget(self._sector_filter)

        self._sort_combo = QComboBox()
        self._sort_combo.setAccessibleName("Sort enterprises")
        self._sort_combo.addItem("Sort: Name (A-Z)", "name")
        self._sort_combo.addItem("Sort: Code", "code")
        self._sort_combo.addItem("Sort: Newest", "newest")
        self._sort_combo.addItem("Sort: Status", "status")
        self._sort_combo.currentIndexChanged.connect(self._on_filter_changed)
        filter_row.addWidget(self._sort_combo)
        self._page_container.add_widget(filter_card)

        # Dedicated state banner for permission restrictions or errors
        self._state_banner = Banner("", tone="warning")
        self._state_banner.hide()
        self._page_container.add_widget(self._state_banner)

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
        self._page_container.add_widget(self._empty_state, 1)

        # Master-detail splitter: SQL-Paginated DataTable | Cached Inspector Panel
        self._splitter = QSplitter(Qt.Orientation.Horizontal)

        self._table: DataTable[Enterprise] = DataTable(
            columns=[
                ColumnDef(
                    key="code",
                    header="Code",
                    display=lambda e: e.code,
                ),
                ColumnDef(
                    key="name",
                    header="Name",
                    display=lambda e: e.name,
                    tooltip=lambda e: (
                        f"{e.code} \u2014 {e.name}"
                        + (
                            f" \u00b7 {', '.join(p for p in (e.district, e.state) if p)}"
                            if (e.district or e.state)
                            else ""
                        )
                    ),
                    stretch=True,
                ),
                ColumnDef(
                    key="sector",
                    header="Sector",
                    display=lambda e: e.sector or "\u2014",
                ),
                ColumnDef(
                    key="status",
                    header="Status",
                    display=lambda e: e.status.value.title(),
                    foreground=_status_fg,
                    icon=_status_icon,
                ),
                ColumnDef(
                    key="net",
                    header="Net Cash Flow",
                    display=self._net_display,
                    sort_value=self._net_sort_value,
                    alignment=Qt.AlignmentFlag.AlignRight,
                    foreground=self._net_foreground,
                    tabular_numerals=True,
                ),
                ColumnDef(
                    key="risk",
                    header="Risk",
                    display=self._risk_display,
                    sort_value=self._risk_sort_value,
                    foreground=self._risk_foreground,
                    icon=self._risk_icon,
                ),
            ],
            empty_icon="enterprises",
            empty_title="No matching enterprises",
            empty_message="Adjust search or filter criteria to view enterprises.",
            paginated=True,
            accessible_name="Enterprises directory table",
        )
        self._table.view.horizontalHeader().setMinimumSectionSize(72)
        self._table.selection_changed.connect(self._on_selection_changed)
        self._table.row_activated.connect(self._open_edit_enterprise)
        self._table.page_requested.connect(self._on_page_requested)
        self._splitter.addWidget(self._table)

        # Right Detail Inspector (reads exclusively from cached page DTOs — zero SQL)
        self._inspector = SectionCard("Enterprise Details", "Select a row to inspect")
        self._inspector.setMinimumWidth(295)

        insp_scroll = QScrollArea()
        insp_scroll.setObjectName("InspectorScroll")
        insp_scroll.setFrameShape(QFrame.Shape.NoFrame)
        insp_scroll.setWidgetResizable(True)
        insp_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        insp_scroll.viewport().setAutoFillBackground(False)

        insp_body = QWidget()
        insp_body.setObjectName("InspectorBody")
        insp_layout = QVBoxLayout(insp_body)
        insp_layout.setContentsMargins(0, 0, SPACING.xs, 0)
        insp_layout.setSpacing(SPACING.sm)

        insp_header = QHBoxLayout()
        self._insp_name = QLabel("No selection")
        self._insp_name.setObjectName("SectionTitle")
        self._insp_name.setWordWrap(True)
        insp_header.addWidget(self._insp_name, 1)
        self._insp_status = StatusBadge("\u2014", tone="neutral")
        insp_header.addWidget(self._insp_status)
        insp_layout.addLayout(insp_header)

        self._insp_meta = QLabel("")
        self._insp_meta.setObjectName("SecondaryLabel")
        self._insp_meta.setWordWrap(True)
        self._insp_meta.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        insp_layout.addWidget(self._insp_meta)

        fin_form = QFormLayout()
        fin_form.setContentsMargins(0, SPACING.xs, 0, SPACING.xs)
        fin_form.setHorizontalSpacing(SPACING.md)
        fin_form.setVerticalSpacing(SPACING.xs)
        self._insp_fin_values: dict[str, FinancialValue] = {
            "income": FinancialValue(None, semantic=True),
            "expense": FinancialValue(None),
            "net": FinancialValue(None, semantic=True),
            "loans": FinancialValue(None),
        }
        for fv in self._insp_fin_values.values():
            fv.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        fin_form.addRow("Income", self._insp_fin_values["income"])
        fin_form.addRow("Expenses", self._insp_fin_values["expense"])
        fin_form.addRow("Net Cash Flow", self._insp_fin_values["net"])
        fin_form.addRow("Loans", self._insp_fin_values["loans"])
        self._fin_section = QWidget()
        self._fin_section.setObjectName("InspectorFinancials")
        self._fin_section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        fin_wrap = QVBoxLayout(self._fin_section)
        fin_wrap.setContentsMargins(0, 0, 0, 0)
        fin_wrap.addLayout(fin_form)
        insp_layout.addWidget(self._fin_section)

        self._insp_fin_note = QLabel("")
        self._insp_fin_note.setObjectName("MutedLabel")
        self._insp_fin_note.setWordWrap(True)
        self._insp_fin_note.hide()
        insp_layout.addWidget(self._insp_fin_note)

        self._insp_risk_badge = RiskBadge(None)
        self._insp_risk_badge.hide()
        insp_layout.addWidget(self._insp_risk_badge)

        self._risk_gauge = RiskGaugeBar()
        self._risk_gauge.hide()
        insp_layout.addWidget(self._risk_gauge)

        self._insp_forecast = QLabel("")
        self._insp_forecast.setObjectName("MutedLabel")
        self._insp_forecast.setWordWrap(True)
        insp_layout.addWidget(self._insp_forecast)

        insp_layout.addStretch(1)
        insp_scroll.setWidget(insp_body)
        self._inspector.body_layout.addWidget(insp_scroll, 1)

        # Quick drilldown buttons pinned cleanly above View / Edit
        drill_row = QHBoxLayout()
        drill_row.setSpacing(SPACING.xs)
        self._btn_open_fin = QPushButton("Financials")
        self._btn_open_fin.setObjectName("GhostButton")
        self._btn_open_fin.setAccessibleName("Open Financials for selected enterprise")
        self._btn_open_fin.setEnabled(False)
        self._btn_open_fin.clicked.connect(lambda: self.navigate_requested.emit("financials"))
        drill_row.addWidget(self._btn_open_fin)

        self._btn_open_fcst = QPushButton("Forecasting")
        self._btn_open_fcst.setObjectName("GhostButton")
        self._btn_open_fcst.setAccessibleName("Open Forecasting for selected enterprise")
        self._btn_open_fcst.setEnabled(False)
        self._btn_open_fcst.clicked.connect(lambda: self.navigate_requested.emit("forecasting"))
        drill_row.addWidget(self._btn_open_fcst)

        self._btn_open_risk = QPushButton("Risk")
        self._btn_open_risk.setObjectName("GhostButton")
        self._btn_open_risk.setAccessibleName("Open Risk Management for selected enterprise")
        self._btn_open_risk.setEnabled(False)
        self._btn_open_risk.clicked.connect(lambda: self.navigate_requested.emit("risk"))
        drill_row.addWidget(self._btn_open_risk)
        self._inspector.body_layout.addLayout(drill_row)

        btn_row = QHBoxLayout()
        self._edit_btn = QPushButton("View / Edit")
        self._edit_btn.setObjectName("PrimaryButton")
        self._edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._edit_btn.setAccessibleName("View or edit selected enterprise")
        self._edit_btn.setEnabled(False)
        self._edit_btn.clicked.connect(self._edit_selected)
        btn_row.addWidget(self._edit_btn, 1)
        self._inspector.body_layout.addLayout(btn_row)

        self._splitter.addWidget(self._inspector)
        self._splitter.setStretchFactor(0, 3)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.setSizes([720, 300])
        self._page_container.add_widget(self._splitter, 1)

    def _net_display(self, ent: Enterprise) -> str:
        summ = self._summaries.get(ent.id)
        if not self._can_read_financials or summ is None:
            return "\u2014"
        return format_currency(summ.net_cash_flow_minor, summ.currency)

    def _net_sort_value(self, ent: Enterprise) -> int:
        summ = self._summaries.get(ent.id)
        if not self._can_read_financials or summ is None:
            return -(10**18)
        return summ.net_cash_flow_minor

    def _net_foreground(self, ent: Enterprise, palette: ColorPalette) -> str:
        summ = self._summaries.get(ent.id)
        if not self._can_read_financials or summ is None:
            return palette.text_tertiary.hex()
        return palette.success.hex() if summ.net_cash_flow_minor >= 0 else palette.danger.hex()

    def _risk_display(self, ent: Enterprise) -> str:
        if self._app_services is None:
            return "\u2014"
        if not self._can_read_risk:
            return "Restricted"
        r = self._latest_risks.get(ent.id)
        if r is None:
            return "Unassessed"
        return f"{r.level.value.title()} ({r.score})"

    def _risk_sort_value(self, ent: Enterprise) -> int:
        r = self._latest_risks.get(ent.id)
        return r.score if r is not None else -1

    def _risk_foreground(self, ent: Enterprise, palette: ColorPalette) -> str:
        r = self._latest_risks.get(ent.id)
        if r is None:
            return palette.text_secondary.hex()
        return {
            RiskLevel.HIGH: palette.risk_high.hex(),
            RiskLevel.MEDIUM: palette.risk_medium.hex(),
            RiskLevel.LOW: palette.risk_low.hex(),
        }.get(r.level, palette.text_secondary.hex())

    def _risk_icon(self, ent: Enterprise, palette: ColorPalette) -> QIcon:
        r = self._latest_risks.get(ent.id)
        return _risk_icon_for_level(r.level if r is not None else None, palette)

    def _on_filter_changed(self) -> None:
        self._page = 1
        self.refresh()

    def _on_page_requested(self, page: int) -> None:
        self._page = max(1, page)
        self.refresh()

    def _on_selection_changed(self, enterprise: object) -> None:
        self._update_inspector_for_enterprise(
            enterprise if isinstance(enterprise, Enterprise) else None
        )

    def _sync_sector_options(self, sectors: tuple[str, ...] | list[str]) -> None:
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

    def refresh(self) -> None:
        has_context = self._service is not None and self._actor is not None
        self._new_btn.setEnabled(has_context)
        self._search_edit.setEnabled(has_context)
        self._status_filter.setEnabled(has_context)
        self._sector_filter.setEnabled(has_context)
        self._sort_combo.setEnabled(has_context)

        if not has_context or self._service is None or self._actor is None:
            self._rows = []
            self._summaries = {}
            self._latest_risks = {}
            self._latest_forecasts = {}
            self._state_banner.hide()
            self._table.set_rows([], total_count=0, page=1, page_size=self._page_size)
            self._splitter.hide()
            self._empty_state.show()
            return

        search_text = self._search_edit.text().strip() or None
        raw_status = str(self._status_filter.currentData() or "")
        status = EnterpriseStatus(raw_status) if raw_status else None
        sector_filter = str(self._sector_filter.currentData() or "") or None
        sort_key = str(self._sort_combo.currentData() or "name")
        is_filtered = bool(search_text or status is not None or sector_filter)

        try:
            if self._app_services is not None:
                pv = self._app_services.analytics.build_enterprise_portfolio_page(
                    self._actor,
                    search=search_text,
                    status=status,
                    sector=sector_filter,
                    sort=sort_key,
                    page=self._page,
                    page_size=self._page_size,
                    forecasting_service=self._app_services.forecasting,
                )
                self._rows = list(pv.items)
                self._page = pv.page
                total_count = pv.total_count
                all_count = pv.all_count
                active_count = pv.active_count
                inactive_count = pv.inactive_count
                high_risk_count = pv.high_risk_count
                sectors: tuple[str, ...] | list[str] = pv.sectors
                self._summaries = dict(pv.summaries)
                self._latest_risks = dict(pv.latest_risks)
                self._latest_forecasts = dict(pv.latest_forecasts)
                self._can_read_financials = pv.can_read_financials
                self._can_read_risk = pv.can_read_risk
                self._can_read_forecasts = pv.can_read_forecasts
                self._currency = pv.currency
            else:
                status_counts = self._service.count_by_status(self._actor)
                all_count = sum(status_counts.values())
                active_count = status_counts.get(EnterpriseStatus.ACTIVE.value, 0)
                inactive_count = max(0, all_count - active_count)
                high_risk_count = None
                sectors = self._service.list_sectors(self._actor)
                page_res = self._service.list_enterprises_page(
                    self._actor,
                    search=search_text,
                    status=status,
                    sector=sector_filter,
                    sort=sort_key,
                    page=self._page,
                    page_size=self._page_size,
                )
                self._rows = list(page_res.items)
                self._page = page_res.page
                total_count = page_res.total_count
                self._summaries = {}
                self._latest_risks = {}
                self._latest_forecasts = {}
                self._can_read_financials = False
                self._can_read_risk = False
                self._can_read_forecasts = False
        except AuthorizationError:
            self._rows = []
            self._splitter.hide()
            self._empty_state.hide()
            self._state_banner.set_tone(
                "warning",
                "You do not have permission to view enterprises. "
                "Contact an administrator if you require access.",
            )
            self._state_banner.show()
            return
        except Exception as exc:
            self._rows = []
            self._splitter.hide()
            self._empty_state.hide()
            self._state_banner.set_tone("danger", f"Unable to load enterprises: {exc}")
            self._state_banner.show()
            return

        self._state_banner.hide()
        self._sync_sector_options(sectors)
        self._kpi_cards["total"].set_value(str(all_count))
        self._kpi_cards["active"].set_value(str(active_count))
        self._kpi_cards["inactive"].set_value(str(inactive_count))
        self._kpi_cards["high_risk"].set_value(
            str(high_risk_count) if high_risk_count is not None else "\u2014"
        )

        self._table.set_rows(
            self._rows,
            total_count=total_count,
            page=self._page,
            page_size=self._page_size,
            is_filtered=is_filtered,
        )

        if not self._rows:
            self._splitter.hide()
            if is_filtered and all_count > 0:
                self._empty_state.hide()
                self._splitter.show()
                self._update_inspector_for_enterprise(None)
            else:
                self._empty_state.show()
                self._update_inspector_for_enterprise(None)
            return

        self._empty_state.hide()
        self._splitter.show()
        self._table.view.selectRow(0)
        self._update_inspector(0)

    def _update_inspector(self, row: int) -> None:
        """Proxy-safe view-row inspector refresh reading solely from cached DTOs (zero SQL)."""
        self._update_inspector_for_enterprise(self._table.row_at_view(row))

    def _update_inspector_for_enterprise(self, ent: Enterprise | None) -> None:
        if ent is None:
            self._selected_enterprise = None
            self._edit_btn.setEnabled(False)
            self._btn_open_fin.setEnabled(False)
            self._btn_open_fcst.setEnabled(False)
            self._btn_open_risk.setEnabled(False)
            self._insp_name.setText("No selection")
            self._insp_status.set_tone("neutral", "\u2014")
            self._insp_meta.setText("")
            self._fin_section.hide()
            self._insp_fin_note.hide()
            self._insp_risk_badge.hide()
            self._risk_gauge.hide()
            self._insp_forecast.setText("")
            return

        self._selected_enterprise = ent
        self._edit_btn.setEnabled(True)
        self._btn_open_fin.setEnabled(True)
        self._btn_open_fcst.setEnabled(True)
        self._btn_open_risk.setEnabled(True)

        self._insp_name.setText(ent.name)
        tone = (
            "success"
            if ent.status == EnterpriseStatus.ACTIVE
            else "neutral"
            if ent.status == EnterpriseStatus.ARCHIVED
            else "warning"
        )
        self._insp_status.set_tone(tone, ent.status.value.title())

        loc = ", ".join(p for p in (ent.village, ent.district, ent.state, ent.country) if p) or "\u2014"
        self._insp_meta.setText(
            f"Code: {ent.code} \u00b7 v{ent.version}\n"
            f"Sector: {ent.sector or '\u2014'}\n"
            f"Owner: {ent.owner_name or '\u2014'}\n"
            f"Location: {loc}\n"
            f"Updated: {format_datetime_human(ent.updated_at)}"
        )

        # Financials strictly from cached batch dictionary (zero SQL)
        if self._app_services is None:
            self._fin_section.hide()
            self._insp_fin_note.hide()
            self._insp_risk_badge.hide()
            self._risk_gauge.hide()
            self._insp_forecast.setText("")
            return

        if self._can_read_financials and ent.id in self._summaries:
            summ = self._summaries[ent.id]
            self._fin_section.show()
            self._insp_fin_note.hide()
            self._insp_fin_values["income"].set_value(
                summ.total_income_minor, currency=summ.currency, semantic=True
            )
            self._insp_fin_values["expense"].set_value(
                summ.total_expense_minor, currency=summ.currency
            )
            self._insp_fin_values["net"].set_value(
                summ.net_cash_flow_minor, currency=summ.currency, semantic=True
            )
            self._insp_fin_values["loans"].set_value(
                summ.outstanding_loan_minor, currency=summ.currency
            )
        else:
            self._fin_section.hide()
            self._insp_fin_note.setText("Financial summary restricted.")
            self._insp_fin_note.show()

        # Risk strictly from cached batch dictionary (zero SQL)
        if self._can_read_risk:
            risk = self._latest_risks.get(ent.id)
            if risk is not None:
                self._insp_risk_badge.hide()
                self._risk_gauge.set_score(risk.score, risk.level.value)
                self._risk_gauge.show()
            else:
                self._risk_gauge.hide()
                self._insp_risk_badge.set_level("unassessed")
                self._insp_risk_badge.show()
        else:
            self._risk_gauge.hide()
            self._insp_risk_badge.set_level("unavailable")
            self._insp_risk_badge.show()

        # Forecast strictly from cached metadata dictionary (zero SQL)
        if self._can_read_forecasts:
            fcst = self._latest_forecasts.get(ent.id)
            if fcst is not None:
                self._insp_forecast.setText(
                    f"Latest forecast: {fcst.horizon_months}m horizon "
                    f"({format_datetime_human(fcst.created_at, include_time=False)})"
                )
            else:
                self._insp_forecast.setText("No forecast run recorded yet.")
        else:
            self._insp_forecast.setText("Forecast metadata restricted.")

    def _emit_change_event(self, dialog: EnterpriseDialog) -> None:
        if self._event_bus is None or dialog.saved_enterprise is None:
            return
        ent_id = dialog.saved_enterprise.id
        if dialog.change_kind == "created":
            self._event_bus.publish(EnterpriseCreated(ent_id))
        elif dialog.change_kind == "updated":
            self._event_bus.publish(EnterpriseUpdated(ent_id))

    def _edit_selected(self) -> None:
        if self._selected_enterprise is None:
            return
        self._open_edit_enterprise(self._selected_enterprise)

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
            self._emit_change_event(dialog)
            self.refresh()

    def _open_edit_dialog(self, row: int, _column: int) -> None:
        if 0 <= row < len(self._rows):
            self._open_edit_enterprise(self._rows[row])

    def _open_edit_enterprise(self, enterprise: object) -> None:
        if self._service is None or self._actor is None:
            return
        if not isinstance(enterprise, Enterprise):
            return
        dialog = EnterpriseDialog(
            self._service,
            self._actor,
            enterprise=enterprise,
            app_services=self._app_services,
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._emit_change_event(dialog)
            self.refresh()
