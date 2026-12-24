"""Risk assessment page displaying score, badge, explainable factors, and recommendations."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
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

from gramcred.domain.entities.identity import AuthorizationError
from gramcred.domain.entities.risk import RiskLevel
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.formatters import format_evidence_text
from gramcred.presentation.design_system.tokens import SPACING

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class RiskPage(QWidget):
    """Explainable risk assessment view backed by RiskService."""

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
            title="Risk",
            subtitle="Explainable risk scoring and advisory recommendations (human-in-the-loop)",
        )
        self._assess_btn = QPushButton("Run Risk Assessment")
        self._assess_btn.setObjectName("PrimaryButton")
        self._assess_btn.clicked.connect(self._run_assessment)
        header.add_action(self._assess_btn)
        layout.addWidget(header)

        row = QHBoxLayout()
        row.addWidget(QLabel("Enterprise:"))
        self._enterprise_combo = QComboBox()
        self._enterprise_combo.currentIndexChanged.connect(self._load_latest)
        row.addWidget(self._enterprise_combo, 1)
        self._badge = QLabel("")
        row.addWidget(self._badge)
        layout.addLayout(row)

        self._empty = EmptyState(
            icon_char="\u26a0",
            title="No risk assessment yet",
            message="Select an enterprise and run a risk assessment to inspect contributing factors.",
        )
        layout.addWidget(self._empty, 1)

        self._factors_table = QTableWidget(0, 4)
        self._factors_table.setHorizontalHeaderLabels(["Code", "Points", "Source", "Evidence"])
        self._factors_table.verticalHeader().setVisible(False)
        self._factors_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._factors_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._factors_table.setAlternatingRowColors(True)
        layout.addWidget(self._factors_table, 1)

        self._recs_label = QLabel("")
        self._recs_label.setObjectName("SecondaryLabel")
        self._recs_label.setWordWrap(True)
        layout.addWidget(self._recs_label)

    def refresh(self) -> None:
        self._enterprise_combo.blockSignals(True)
        self._enterprise_combo.clear()
        if self._services is not None and self._actor is not None:
            for ent in self._services.enterprises.list_enterprises(self._actor):
                self._enterprise_combo.addItem(f"{ent.code} — {ent.name}", ent.id)
        self._enterprise_combo.blockSignals(False)
        self._load_latest()

    def _load_latest(self) -> None:
        if self._services is None or self._actor is None:
            self._factors_table.hide()
            self._empty.show()
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            self._badge.setText("")
            self._recs_label.setText("")
            self._factors_table.hide()
            self._empty.show()
            return

        results = self._services.risk.list_assessments(self._actor, ent_id, limit=1)
        if not results:
            self._badge.setText("")
            self._recs_label.setText("")
            self._factors_table.hide()
            self._empty.show()
            return

        item = results[0]
        obj_name = {
            RiskLevel.LOW: "RiskLow",
            RiskLevel.MEDIUM: "RiskMedium",
            RiskLevel.HIGH: "RiskHigh",
        }[item.level]
        self._badge.setObjectName(obj_name)
        self._badge.setText(f"{item.level.value.upper()} RISK ({item.score}/100)")
        self._badge.style().unpolish(self._badge)
        self._badge.style().polish(self._badge)

        self._empty.hide()
        self._factors_table.show()
        self._factors_table.setRowCount(len(item.factors))
        for idx, fac in enumerate(item.factors):
            self._factors_table.setItem(idx, 0, QTableWidgetItem(fac.code))
            self._factors_table.setItem(idx, 1, QTableWidgetItem(str(fac.points)))
            self._factors_table.setItem(idx, 2, QTableWidgetItem(fac.source))
            self._factors_table.setItem(
                idx,
                3,
                QTableWidgetItem(format_evidence_text(fac.evidence)),
            )

        if item.recommendations:
            rec_lines = [
                f"- {r.reason} ({r.time_window}) — {r.disclaimer}"
                for r in item.recommendations
            ]
            self._recs_label.setText("\n".join(rec_lines))
        else:
            self._recs_label.setText("No elevated risk recommendations triggered.")

    def _run_assessment(self) -> None:
        if self._services is None or self._actor is None:
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            return
        try:
            dataset = self._services.pipeline.build_feature_dataset(
                enterprise_id=ent_id,
                location_key="default",
                commodity="general",
                start_date="2020-01-01",
                end_date=date.today().isoformat(),
            )
            summary = self._services.financials.get_summary(self._actor, ent_id)
            self._services.risk.assess_risk(
                self._actor,
                enterprise_id=ent_id,
                dataset_id=dataset.id,
                outstanding_loan_minor=summary.outstanding_loan_minor,
            )
            self._load_latest()
        except (ValueError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Risk Assessment Error", str(exc))
