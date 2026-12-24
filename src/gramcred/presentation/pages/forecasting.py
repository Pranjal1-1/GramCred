"""Forecasting page displaying horizon projections, uncertainty bands, and backtest metrics."""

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

from gramcred.domain.entities.financial import minor_to_decimal
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.formatters import format_currency
from gramcred.presentation.design_system.tokens import SPACING

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


class ForecastingPage(QWidget):
    """Advisory cash-flow forecasting page backed by ForecastingService."""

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
            title="Forecasting",
            subtitle="Advisory projections with uncertainty intervals and model provenance",
        )
        self._run_btn = QPushButton("Run 3-Month Forecast")
        self._run_btn.setObjectName("PrimaryButton")
        self._run_btn.clicked.connect(self._run_forecast)
        header.add_action(self._run_btn)
        layout.addWidget(header)

        row = QHBoxLayout()
        row.addWidget(QLabel("Enterprise:"))
        self._enterprise_combo = QComboBox()
        self._enterprise_combo.currentIndexChanged.connect(self._load_latest)
        row.addWidget(self._enterprise_combo, 1)
        layout.addLayout(row)

        self._meta_label = QLabel("")
        self._meta_label.setObjectName("SecondaryLabel")
        self._meta_label.setWordWrap(True)
        layout.addWidget(self._meta_label)

        self._empty = EmptyState(
            icon_char="\u2197",
            title="No forecasts yet",
            message="Select an enterprise with recorded transactions and run a baseline forecast.",
        )
        layout.addWidget(self._empty, 1)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(
            ["Period", "Lower Bound", "Point Estimate", "Upper Bound"]
        )
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.setAlternatingRowColors(True)
        layout.addWidget(self._table, 1)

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
            self._table.hide()
            self._empty.show()
            return
        ent_id = self._enterprise_combo.currentData()
        if not isinstance(ent_id, str):
            self._meta_label.setText("")
            self._table.hide()
            self._empty.show()
            return

        runs = self._services.forecasting.list_runs(self._actor, ent_id, limit=1)
        if not runs:
            self._meta_label.setText("")
            self._table.hide()
            self._empty.show()
            return

        run = runs[0]
        metrics_txt = (
            f" | Backtest MAE: {format_currency(run.metrics.mae_minor)}, "
            f"RMSE: {format_currency(run.metrics.rmse_minor)}"
            if run.metrics is not None
            else ""
        )
        self._meta_label.setText(
            f"Model: {run.model_name} v{run.model_version}{metrics_txt}\n{run.data_quality_note}"
        )
        self._empty.hide()
        self._table.show()
        self._table.setRowCount(len(run.points))
        for idx, pt in enumerate(run.points):
            self._table.setItem(idx, 0, QTableWidgetItem(pt.period))
            self._table.setItem(idx, 1, QTableWidgetItem(str(minor_to_decimal(pt.lower_bound_minor))))
            self._table.setItem(
                idx,
                2,
                QTableWidgetItem(str(minor_to_decimal(pt.point_estimate_minor))),
            )
            self._table.setItem(idx, 3, QTableWidgetItem(str(minor_to_decimal(pt.upper_bound_minor))))

    def _run_forecast(self) -> None:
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
            self._services.forecasting.run_forecast(
                self._actor,
                enterprise_id=ent_id,
                dataset_id=dataset.id,
                horizon_months=3,
            )
            self._load_latest()
        except (ValueError, AuthorizationError) as exc:
            QMessageBox.warning(self, "Forecast Error", str(exc))
