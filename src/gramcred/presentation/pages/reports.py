"""Reports page: reproducible SHA-256 snapshots and safe CSV/JSON exports."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gramcred.application.analytics_service import ReportSnapshot
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.formatters import format_datetime_human, humanize_label
from gramcred.presentation.design_system.tokens import SPACING

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class ReportsPage(QWidget):
    """Generates and exports snapshot-reproducible portfolio reports."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._reports: list[ReportSnapshot] = []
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
            title="Reports",
            subtitle="Snapshot-reproducible portfolio reports and audited exports",
        )
        self._gen_btn = QPushButton("Generate Snapshot")
        self._gen_btn.setObjectName("PrimaryButton")
        self._gen_btn.clicked.connect(self._generate_report)
        header.add_action(self._gen_btn)

        self._csv_btn = QPushButton("Export CSV")
        self._csv_btn.setObjectName("SecondaryButton")
        self._csv_btn.clicked.connect(lambda: self._export("csv"))
        header.add_action(self._csv_btn)

        self._json_btn = QPushButton("Export JSON")
        self._json_btn.setObjectName("SecondaryButton")
        self._json_btn.clicked.connect(lambda: self._export("json"))
        header.add_action(self._json_btn)
        layout.addWidget(header)

        self._empty = EmptyState(
            icon_char="\u2637",
            title="No reports generated yet",
            message="Generate a portfolio snapshot to create a verifiable, exportable report.",
        )
        layout.addWidget(self._empty, 1)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["Title", "Type", "SHA-256", "Created"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.setAlternatingRowColors(True)
        layout.addWidget(self._table, 1)

    def refresh(self) -> None:
        if self._services is None or self._actor is None:
            self._reports = []
            self._table.hide()
            self._empty.show()
            return
        import json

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
            self._table.hide()
            self._empty.show()
            return

        self._empty.hide()
        self._table.show()
        self._table.setRowCount(len(self._reports))
        for idx, rep in enumerate(self._reports):
            self._table.setItem(idx, 0, QTableWidgetItem(rep.title))
            self._table.setItem(idx, 1, QTableWidgetItem(humanize_label(rep.report_type)))
            self._table.setItem(idx, 2, QTableWidgetItem(rep.content_sha256[:16] + "..."))
            self._table.setItem(idx, 3, QTableWidgetItem(format_datetime_human(rep.created_at)))

    def _generate_report(self) -> None:
        if self._services is None or self._actor is None:
            return
        try:
            self._services.analytics.create_portfolio_report(self._actor)
            self.refresh()
        except AuthorizationError as exc:
            QMessageBox.warning(self, "Permission Denied", str(exc))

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
