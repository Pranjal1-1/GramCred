"""Reports page — Calm Precision Fintech report catalogue, live preview, and exports.

Preserves snapshot SHA-256 reproducibility, AnalyticsService atomic CSV/JSON
exports, and RBAC permission checks. Never claims success unless an operation
actually succeeds.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QGridLayout,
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

from gramcred.application.analytics_service import ReportSnapshot
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.infrastructure.database.engine import connection_read
from gramcred.presentation.design_system.charts import RiskDonutChart
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    KpiCard,
    SectionCard,
    StatusBadge,
)
from gramcred.presentation.design_system.formatters import (
    format_currency,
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
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class ReportsPage(QWidget):
    """Report catalogue, snapshot history, visual preview, and audited CSV/JSON exports."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._reports: list[ReportSnapshot] = []
        self._palette: ColorPalette = LIGHT_PALETTE
        self._setup_ui()
        self.apply_theme(self._palette)

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        self._services = services
        self._actor = actor
        self.refresh()

    def apply_theme(self, palette: ColorPalette) -> None:
        self._palette = palette
        self._empty.apply_theme(palette)
        self._csv_btn.setIcon(svg_icon("download", palette.text_primary.hex(), size=15))
        self._json_btn.setIcon(svg_icon("download", palette.text_primary.hex(), size=15))
        self._refresh_btn.setIcon(svg_icon("refresh", palette.text_primary.hex(), size=15))
        for card in self._preview_kpis.values():
            card.apply_theme(palette)
        self._preview_donut.apply_theme(palette)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        header = PageHeader(
            title="Reports",
            subtitle="Report catalogue, SHA-256 reproducible snapshots, live preview, and audited exports",
        )
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setIconSize(QSize(15, 15))
        self._refresh_btn.clicked.connect(self.refresh)
        header.add_action(self._refresh_btn)

        self._gen_btn = QPushButton("Generate Snapshot")
        self._gen_btn.setObjectName("PrimaryButton")
        self._gen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._gen_btn.clicked.connect(self._generate_report)
        header.add_action(self._gen_btn)
        layout.addWidget(header)

        # Report Catalogue & Generation Parameters
        cat_card = QFrame()
        cat_card.setObjectName("SectionCard")
        cat_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        cat_layout = QHBoxLayout(cat_card)
        cat_layout.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        cat_layout.setSpacing(SPACING.sm)

        cat_layout.addWidget(QLabel("Report Title:"))
        self._title_input = QLineEdit("Portfolio Summary Report")
        self._title_input.setPlaceholderText("Enter report snapshot title")
        cat_layout.addWidget(self._title_input, 2)

        cat_layout.addWidget(QLabel("Currency:"))
        self._currency_combo = QComboBox()
        self._currency_combo.addItem("INR", "INR")
        self._currency_combo.addItem("USD", "USD")
        cat_layout.addWidget(self._currency_combo)

        cat_note = StatusBadge("Type: Portfolio Summary", tone="info")
        cat_layout.addWidget(cat_note)
        layout.addWidget(cat_card)

        self._empty = EmptyState(
            icon_char="reports",
            title="No reports generated yet",
            message=(
                "Generate a reproducible portfolio snapshot to verify totals with a SHA-256 "
                "content hash and export audited CSV or JSON files."
            ),
            action_label="Generate Snapshot",
        )
        self._empty.action_requested.connect(self._generate_report)
        layout.addWidget(self._empty, 1)

        # Master-detail Splitter: History Table | Live Report Preview
        self._splitter = QSplitter(Qt.Orientation.Horizontal)

        hist_card = SectionCard("Snapshot History", "Select a snapshot to inspect & export")
        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["Title", "Type", "SHA-256", "Created"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setAlternatingRowColors(True)
        th = self._table.horizontalHeader()
        th.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        th.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._table.currentCellChanged.connect(lambda r, _c, _pr, _pc: self._preview_row(r))
        hist_card.body_layout.addWidget(self._table)
        self._splitter.addWidget(hist_card)

        # Right preview panel
        self._preview_card = SectionCard("Report Preview", "Verified snapshot payload")
        self._sha_badge = StatusBadge("-", tone="success")
        self._preview_card.add_header_widget(self._sha_badge)

        self._preview_meta = QLabel("")
        self._preview_meta.setObjectName("MutedLabel")
        self._preview_meta.setWordWrap(True)
        self._preview_card.body_layout.addWidget(self._preview_meta)

        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(SPACING.sm)
        self._preview_kpis: dict[str, KpiCard] = {
            "enterprises": KpiCard("Enterprises", "-", accent_tone="primary"),
            "income": KpiCard("Total Income", "-", accent_tone="success"),
            "expense": KpiCard("Total Expenses", "-", accent_tone="danger"),
            "net": KpiCard("Net Cash Flow", "-", accent_tone="primary"),
            "loans": KpiCard("Outstanding Loans", "-", accent_tone="warning"),
        }
        kpi_grid.addWidget(self._preview_kpis["enterprises"], 0, 0)
        kpi_grid.addWidget(self._preview_kpis["loans"], 0, 1)
        kpi_grid.addWidget(self._preview_kpis["income"], 1, 0)
        kpi_grid.addWidget(self._preview_kpis["expense"], 1, 1)
        kpi_grid.addWidget(self._preview_kpis["net"], 2, 0, 1, 2)
        self._preview_card.body_layout.addLayout(kpi_grid)

        self._preview_donut = RiskDonutChart()
        self._preview_donut.setMinimumHeight(180)
        self._preview_card.body_layout.addWidget(self._preview_donut)

        export_row = QHBoxLayout()
        export_row.setSpacing(SPACING.sm)
        self._csv_btn = QPushButton("Export CSV")
        self._csv_btn.setObjectName("SecondaryButton")
        self._csv_btn.setIconSize(QSize(15, 15))
        self._csv_btn.clicked.connect(lambda: self._export("csv"))
        export_row.addWidget(self._csv_btn, 1)

        self._json_btn = QPushButton("Export JSON")
        self._json_btn.setObjectName("SecondaryButton")
        self._json_btn.setIconSize(QSize(15, 15))
        self._json_btn.clicked.connect(lambda: self._export("json"))
        export_row.addWidget(self._json_btn, 1)
        self._preview_card.body_layout.addLayout(export_row)

        self._splitter.addWidget(self._preview_card)
        self._splitter.setStretchFactor(0, 3)
        self._splitter.setStretchFactor(1, 2)
        layout.addWidget(self._splitter, 1)

    def refresh(self) -> None:
        has_ctx = self._services is not None and self._actor is not None
        self._gen_btn.setEnabled(has_ctx)
        self._csv_btn.setEnabled(False)
        self._json_btn.setEnabled(False)
        if not has_ctx or self._services is None or self._actor is None:
            self._reports = []
            self._splitter.hide()
            self._empty.show()
            return

        with connection_read(self._services.conn):
            rows = self._services.conn.execute(
                """
                SELECT id, report_type, title, content_sha256, payload_json, created_by, created_at
                FROM reports
                ORDER BY created_at DESC
                LIMIT 50
                """
            ).fetchall()
        self._reports = [
            ReportSnapshot(
                id=str(r["id"]),
                report_type=str(r["report_type"]),
                title=str(r["title"]),
                content_sha256=str(r["content_sha256"]),
                payload=json.loads(str(r["payload_json"])),
                created_by=str(r["created_by"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]
        if not self._reports:
            self._table.setRowCount(0)
            self._splitter.hide()
            self._empty.show()
            return

        self._empty.hide()
        self._splitter.show()
        self._csv_btn.setEnabled(True)
        self._json_btn.setEnabled(True)
        self._table.setRowCount(len(self._reports))
        for idx, rep in enumerate(self._reports):
            self._table.setItem(idx, 0, QTableWidgetItem(rep.title))
            self._table.setItem(idx, 1, QTableWidgetItem(humanize_label(rep.report_type)))
            self._table.setItem(idx, 2, QTableWidgetItem(rep.content_sha256[:16] + "..."))
            self._table.setItem(idx, 3, QTableWidgetItem(format_datetime_human(rep.created_at)))
        self._table.selectRow(0)
        self._preview_row(0)

    def _preview_row(self, row: int) -> None:
        if row < 0 or row >= len(self._reports):
            return
        rep = self._reports[row]
        pl = rep.payload
        curr = str(pl.get("currency", "INR"))
        self._sha_badge.set_tone("success", f"SHA: {rep.content_sha256[:10]}")
        self._preview_meta.setText(
            f"{rep.title} · {humanize_label(rep.report_type)}\n"
            f"Generated {format_datetime_human(rep.created_at)} · Reproducible snapshot"
        )
        self._preview_kpis["enterprises"].set_value(
            f"{pl.get('active_enterprises', 0)} / {pl.get('total_enterprises', 0)}"
        )
        self._preview_kpis["income"].set_value(
            format_currency(int(pl.get("total_income_minor", 0)), curr)
        )
        self._preview_kpis["expense"].set_value(
            format_currency(int(pl.get("total_expense_minor", 0)), curr)
        )
        net = int(pl.get("net_cash_flow_minor", 0))
        self._preview_kpis["net"].set_tone("success" if net >= 0 else "danger")
        self._preview_kpis["net"].set_value(format_currency(net, curr))
        self._preview_kpis["loans"].set_value(
            format_currency(int(pl.get("total_outstanding_loan_minor", 0)), curr)
        )
        self._preview_donut.set_counts(
            low=int(pl.get("risk_low_count", 0)),
            medium=int(pl.get("risk_medium_count", 0)),
            high=int(pl.get("risk_high_count", 0)),
        )

    def _generate_report(self) -> None:
        if self._services is None or self._actor is None:
            return
        title = self._title_input.text().strip() or "Portfolio Summary Report"
        currency = str(self._currency_combo.currentData() or "INR")
        try:
            self._services.analytics.create_portfolio_report(
                self._actor,
                title=title,
                currency=currency,
            )
            self.refresh()
        except AuthorizationError as exc:
            QMessageBox.warning(self, "Permission Denied", str(exc))
        except Exception as exc:
            QMessageBox.warning(self, "Report Generation Error", str(exc))

    def _export(self, fmt: str) -> None:
        if self._services is None or self._actor is None or not self._reports:
            return
        row = max(0, self._table.currentRow())
        report = self._reports[min(row, len(self._reports) - 1)]
        export_dir = self._services.data_dir / "exports"
        try:
            out_path = (
                self._services.analytics.export_report_csv(self._actor, report, export_dir)
                if fmt == "csv"
                else self._services.analytics.export_report_json(self._actor, report, export_dir)
            )
            QMessageBox.information(self, "Export Complete", f"Saved report to:\n{out_path}")
        except AuthorizationError as exc:
            QMessageBox.warning(self, "Permission Denied", str(exc))
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Export Error", str(exc))
