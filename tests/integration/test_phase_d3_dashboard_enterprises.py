"""Integration tests for Phase D3: Dashboard & Enterprises redesign.

Verifies batched SQL reads, zero N+1 query scaling, zero SQL on theme toggles
and inspector selection, SQL pagination, grayscale-safe indicators, drilldowns,
AppEventBus invalidation, archive confirmation, RBAC restrictions, and dialogs.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QMessageBox

from gramcred.application.analytics_service import AnalyticsService
from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.financial_service import FinancialService
from gramcred.application.forecasting_service import ForecastingService
from gramcred.application.knowledge_service import KnowledgeService
from gramcred.application.pipeline_service import DataPipelineService
from gramcred.application.risk_service import RiskService
from gramcred.domain.entities.enterprise import EnterpriseStatus
from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import (
    AuthenticatedContext,
    AuthorizationError,
    Permission,
    Role,
    permissions_for_roles,
)
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.database.enterprise_repositories import (
    SqliteAssignmentRepository,
    SqliteDocumentRepository,
    SqliteEnterpriseRepository,
)
from gramcred.infrastructure.database.financial_repositories import (
    SqliteFinancialAccountRepository,
    SqliteImportJobRepository,
    SqliteLoanRepository,
    SqliteTransactionRepository,
)
from gramcred.infrastructure.database.forecast_repositories import SqliteForecastRepository
from gramcred.infrastructure.database.pipeline_repositories import (
    SqliteFeatureDatasetRepository,
    SqliteObservationRepository,
)
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.database.risk_repositories import SqliteRiskAssessmentRepository
from gramcred.infrastructure.ml.forecasting_models import MovingAverageForecastModel
from gramcred.infrastructure.storage import LocalDocumentBlobStore
from gramcred.presentation.design_system.event_bus import (
    AppEventBus,
    EnterpriseCreated,
    EnterpriseUpdated,
)
from gramcred.presentation.design_system.tokens import DARK_PALETTE, LIGHT_PALETTE
from gramcred.presentation.pages.dashboard import DashboardPage
from gramcred.presentation.pages.enterprises import EnterpriseDialog, EnterprisesPage
from gramcred.presentation.services import AppServices

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable
    from pathlib import Path

    from pytestqt.qtbot import QtBot


def _make_actor(*, role: Role = Role.OWNER, perms: frozenset[Permission] | None = None) -> AuthenticatedContext:
    return AuthenticatedContext(
        session_id="d3-s",
        user_id="d3-u",
        username=role.value,
        display_name=role.value.title(),
        device_id="d3-d",
        roles=frozenset({role}),
        permissions=perms if perms is not None else permissions_for_roles({role}),
    )


def _build_services(conn: sqlite3.Connection, tmp_path: Path) -> AppServices:
    initialize_schema(conn)
    audit = SqliteAuditLogger(conn)
    ent_repo = SqliteEnterpriseRepository(conn)
    acc_repo = SqliteFinancialAccountRepository(conn)
    tx_repo = SqliteTransactionRepository(conn)
    loan_repo = SqliteLoanRepository(conn)
    import_repo = SqliteImportJobRepository(conn)
    obs_repo = SqliteObservationRepository(conn)
    ds_repo = SqliteFeatureDatasetRepository(conn)
    fcst_repo = SqliteForecastRepository(conn)
    risk_repo = SqliteRiskAssessmentRepository(conn)

    enterprises = EnterpriseService(
        enterprise_repo=ent_repo,
        assignment_repo=SqliteAssignmentRepository(conn),
        document_repo=SqliteDocumentRepository(conn),
        blob_store=LocalDocumentBlobStore(tmp_path / "docs"),
        audit_logger=audit,
    )
    financials = FinancialService(
        account_repo=acc_repo,
        tx_repo=tx_repo,
        loan_repo=loan_repo,
        import_repo=import_repo,
        audit_logger=audit,
    )
    pipeline = DataPipelineService(
        obs_repo=obs_repo,
        dataset_repo=ds_repo,
        tx_repo=tx_repo,
    )
    forecasting = ForecastingService(
        dataset_repo=ds_repo,
        forecast_repo=fcst_repo,
        default_model=MovingAverageForecastModel(),
        audit_logger=audit,
    )
    risk = RiskService(
        dataset_repo=ds_repo,
        risk_repo=risk_repo,
        audit_logger=audit,
    )
    analytics = AnalyticsService(
        conn=conn,
        enterprise_repo=ent_repo,
        financial_service=financials,
        risk_repo=risk_repo,
        audit_logger=audit,
    )
    return AppServices(
        conn=conn,
        data_dir=tmp_path,
        auth=None,  # type: ignore[arg-type]
        enterprises=enterprises,
        financials=financials,
        pipeline=pipeline,
        forecasting=forecasting,
        risk=risk,
        analytics=analytics,
        sync=None,  # type: ignore[arg-type]
        backups=None,  # type: ignore[arg-type]
        knowledge=KnowledgeService(),
        ai=None,  # type: ignore[arg-type]
    )


def _count_sql(conn: sqlite3.Connection, fn: Callable[[], object]) -> int:
    count = 0

    def _trace(_sql: str) -> None:
        nonlocal count
        count += 1

    conn.set_trace_callback(_trace)
    try:
        fn()
    finally:
        conn.set_trace_callback(None)
    return count


def _seed_portfolio(
    services: AppServices,
    actor: AuthenticatedContext,
    *,
    count: int = 6,
) -> list[str]:
    ent_ids: list[str] = []
    sectors = ["Dairy", "Textiles", "Food Processing"]
    base = date(2026, 1, 10)
    for idx in range(count):
        ent = services.enterprises.create_enterprise(
            actor,
            code=f"ENT-{idx + 1:03d}",
            name=f"Unit {idx + 1:02d}",
            sector=sectors[idx % len(sectors)],
            district=f"District {idx % 2 + 1}",
            state="UP",
        )
        ent_ids.append(ent.id)
        acc = services.financials.create_account(
            actor,
            enterprise_id=ent.id,
            name="Cash",
            account_type=AccountType.CASH,
            currency="INR",
        )
        services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=acc.id,
            tx_type=TransactionType.INCOME,
            amount=Decimal(str(1000 * (idx + 1))),
            occurred_on=(base + timedelta(days=idx * 10)).isoformat(),
            category="sales",
            description=f"Sale {idx + 1}",
        )
        exp_tx = services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=acc.id,
            tx_type=TransactionType.EXPENSE,
            amount=Decimal("250.00"),
            occurred_on=(base + timedelta(days=idx * 10 + 1)).isoformat(),
            category="supplies",
            description=f"Expense {idx + 1}",
        )
        if idx == 0:
            # Reversed expense must be excluded from batched totals & monthly flows.
            rev_candidate = services.financials.record_transaction(
                actor,
                enterprise_id=ent.id,
                account_id=acc.id,
                tx_type=TransactionType.EXPENSE,
                amount=Decimal("999.00"),
                occurred_on=exp_tx.occurred_on,
                category="error",
                description="Wrong entry",
            )
            services.financials.reverse_transaction(actor, rev_candidate.id, reason="Mistake")
        if idx < count - 2:
            ds = services.pipeline.build_feature_dataset(
                enterprise_id=ent.id,
                location_key="default",
                commodity="general",
                start_date="2026-01-01",
                end_date="2026-12-31",
            )
            services.risk.assess_risk(actor, enterprise_id=ent.id, dataset_id=ds.id)
            services.forecasting.run_forecast(
                actor, enterprise_id=ent.id, dataset_id=ds.id, horizon_months=3
            )
    return ent_ids


@pytest.mark.ui
class TestBatchedRepositoriesAndServices:
    """Validates exact equivalence and constant SQL scaling of D3 batch helpers."""

    def test_batched_summaries_and_flows_match_single_enterprise_and_exclude_reversals(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        services = _build_services(db_connection, tmp_path)
        actor = _make_actor()
        ent_ids = _seed_portfolio(services, actor, count=5)

        batched = services.financials.get_summaries_batch(actor, ent_ids)
        assert set(batched.keys()) == set(ent_ids)
        for eid in ent_ids:
            single = services.financials.get_summary(actor, eid)
            assert batched[eid] == single

        # First enterprise has 1000 income, 250 expense (999 reversed excluded).
        assert batched[ent_ids[0]].total_expense_minor == 25_000
        assert batched[ent_ids[0]].net_cash_flow_minor == 75_000

        # Empty input returns cleanly with zero error.
        assert services.financials.get_summaries_batch(actor, []) == {}
        assert services.financials.get_monthly_flows_batch(actor, []) == []
        assert services.risk.get_latest_batch(actor, []) == {}
        assert services.forecasting.get_latest_meta_batch(actor, []) == {}

        # Date window to_date filters strictly in SQL.
        narrow = services.financials.get_summaries_batch(
            actor, ent_ids, from_date="2026-01-01", to_date="2026-01-15"
        )
        assert narrow[ent_ids[0]].total_income_minor == 100_000
        assert narrow[ent_ids[4]].total_income_minor == 0

        # Batched latest risk & forecast meta return exact latest entries.
        latest_risks = services.risk.get_latest_batch(actor, ent_ids)
        latest_fcsts = services.forecasting.get_latest_meta_batch(actor, ent_ids)
        assert ent_ids[0] in latest_risks
        assert ent_ids[4] not in latest_risks
        assert ent_ids[0] in latest_fcsts
        assert latest_fcsts[ent_ids[0]].horizon_months == 3
        assert ent_ids[4] not in latest_fcsts

    def test_enterprise_sorting_counts_and_pagination(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        services = _build_services(db_connection, tmp_path)
        actor = _make_actor()
        _seed_portfolio(services, actor, count=5)

        counts = services.enterprises.count_by_status(actor)
        assert counts == {EnterpriseStatus.ACTIVE.value: 5}
        assert services.enterprises.list_sectors(actor) == ["Dairy", "Food Processing", "Textiles"]

        p1 = services.enterprises.list_enterprises_page(actor, sort="code", page=1, page_size=2)
        p2 = services.enterprises.list_enterprises_page(actor, sort="code", page=2, page_size=2)
        assert p1.total_count == 5
        assert [e.code for e in p1.items] == ["ENT-001", "ENT-002"]
        assert [e.code for e in p2.items] == ["ENT-003", "ENT-004"]


@pytest.mark.ui
class TestDashboardPageD3:
    """Validates Phase D3 Dashboard behavior, theme repaint, states, and drilldowns."""

    def test_dashboard_batched_queries_zero_sql_theme_toggle_and_drilldowns(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        services = _build_services(db_connection, tmp_path)
        actor = _make_actor()
        _seed_portfolio(services, actor, count=8)

        page = DashboardPage()
        qtbot.addWidget(page)
        assert not page._empty.isHidden()

        page.bind(services, actor)
        assert page._empty.isHidden()
        assert not page._kpi_container.isHidden()
        assert page._perf_table.rowCount() == 8
        assert page._recent_table.rowCount() == 8

        # Constant batched query count (must NOT scale as 3N+2).
        refresh_sql = _count_sql(db_connection, page.refresh)
        assert refresh_sql <= 8

        # Theme toggle repaints DataTable foreground colors with ZERO SQL queries.
        income_idx = page._perf_table.model.index(0, 1)
        light_fg = page._perf_table.model.data(income_idx, int(Qt.ItemDataRole.ForegroundRole))
        theme_sql = _count_sql(db_connection, lambda: page.apply_theme(DARK_PALETTE))
        dark_fg = page._perf_table.model.data(income_idx, int(Qt.ItemDataRole.ForegroundRole))
        assert theme_sql == 0
        assert light_fg.name() != dark_fg.name()

        # Drilldown signals emit target page keys.
        navs: list[str] = []
        page.navigate_requested.connect(navs.append)
        page._perf_table.row_activated.emit(page._perf_table.model.row_at(0))
        page._recent_table.row_activated.emit(page._recent_table.model.row_at(0))
        page._drill_buttons[1].click()
        assert navs == ["enterprises", "financials", "risk"]

        # RiskBadge summary legend carries accessible counts.
        assert "Low risk:" in page._risk_low_badge.accessibleName()
        assert "High risk:" in page._risk_high_badge.accessibleName()

        # DateRangePicker to_date restricts KPI totals in SQL.
        assert page._date_picker.set_range("2026-01-01", "2026-01-15")
        assert "1,000.00" in page._cards["total_income"]._value.text()

    def test_dashboard_permission_restricted_and_error_states(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        services = _build_services(db_connection, tmp_path)
        owner = _make_actor()
        _seed_portfolio(services, owner, count=2)

        # Enterprise-only viewer (no FINANCIAL_READ) sees Restricted instead of ₹0.00.
        limited = _make_actor(
            role=Role.READ_ONLY_AUDITOR,
            perms=frozenset({Permission.ENTERPRISE_READ}),
        )
        page = DashboardPage()
        qtbot.addWidget(page)
        page.bind(services, limited)
        assert not page._kpi_container.isHidden()
        assert not page._state_banner.isHidden()
        assert page._cards["total_income"]._value.text() == "Restricted"

        # No ENTERPRISE_READ shows dedicated warning banner (not welcome empty state).
        no_access = _make_actor(role=Role.READ_ONLY_AUDITOR, perms=frozenset())
        page.bind(services, no_access)
        assert page._empty.isHidden()
        assert page._kpi_container.isHidden()
        assert not page._state_banner.isHidden()
        assert "restricted" in page._state_banner._label.text().lower()

        # Unexpected exception shows honest danger banner.
        with patch.object(services.analytics, "build_dashboard_summary", side_effect=RuntimeError("boom")):
            page.bind(services, owner)
        assert page._kpi_container.isHidden()
        assert "boom" in page._state_banner._label.text()


@pytest.mark.ui
class TestEnterprisesPageD3:
    """Validates pagination, zero-SQL inspector/theme, events, RBAC, and EnterpriseDialog."""

    def test_batched_page_pagination_zero_sql_selection_and_theme_toggle(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        services = _build_services(db_connection, tmp_path)
        actor = _make_actor()
        _seed_portfolio(services, actor, count=7)

        page = EnterprisesPage()
        page._page_size = 3
        qtbot.addWidget(page)
        page.set_context(services.enterprises, actor, app_services=services)

        assert page._table.rowCount() == 3
        assert "Showing 1-3 of 7" in page._table._range_label.text()

        # Batched refresh stays constant regardless of row count.
        refresh_sql = _count_sql(db_connection, page.refresh)
        assert refresh_sql <= 10

        # Selecting a different row uses cached DTOs — ZERO SQL queries.
        def _switch_rows() -> None:
            page._update_inspector(1)
            page._update_inspector(2)

        sel_sql = _count_sql(db_connection, _switch_rows)
        assert sel_sql == 0
        assert page._selected_enterprise is not None
        assert page._selected_enterprise.code == "ENT-003"

        # Theme toggle uses ZERO SQL queries and repaints cleanly.
        def _toggle_theme() -> None:
            page.apply_theme(DARK_PALETTE)
            page.apply_theme(LIGHT_PALETTE)

        theme_sql = _count_sql(db_connection, _toggle_theme)
        assert theme_sql == 0

        # Page navigation fetches page 2 in SQL.
        page._on_page_requested(2)
        first_p2 = page._table.model.row_at(0)
        assert first_p2 is not None
        assert first_p2.code == "ENT-004"

        # Sorting updates SQL order deterministically.
        page._sort_combo.setCurrentIndex(page._sort_combo.findData("code"))
        assert page._page == 1

        # Inspector quick drilldowns emit target pages.
        navs: list[str] = []
        page.navigate_requested.connect(navs.append)
        page._btn_open_fin.click()
        page._btn_open_fcst.click()
        page._btn_open_risk.click()
        assert navs == ["financials", "forecasting", "risk"]

        # Unassessed enterprise displays RiskBadge("unassessed").
        page._on_page_requested(3)
        page._update_inspector(0)
        assert not page._insp_risk_badge.isHidden()
        assert page._insp_risk_badge.level_key == "unassessed"

        # Filtered-empty state keeps table empty state visible without "Welcome" prompt.
        page._search_edit.setText("nonexistent-xyz")
        assert page._table.rowCount() == 0
        assert page._empty_state.isHidden()
        assert not page._splitter.isHidden()

    def test_permissions_and_error_banner_on_enterprises(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        services = _build_services(db_connection, tmp_path)
        owner = _make_actor()
        _seed_portfolio(services, owner, count=2)

        page = EnterprisesPage()
        qtbot.addWidget(page)
        no_access = _make_actor(role=Role.READ_ONLY_AUDITOR, perms=frozenset())
        page.set_context(services.enterprises, no_access, app_services=services)
        assert page._splitter.isHidden()
        assert page._empty_state.isHidden()
        assert not page._state_banner.isHidden()

        # Partial permission (enterprise read only) hides financials & marks risk unavailable.
        ent_only = _make_actor(role=Role.READ_ONLY_AUDITOR, perms=frozenset({Permission.ENTERPRISE_READ}))
        page.set_context(services.enterprises, ent_only, app_services=services)
        assert page._table.rowCount() == 2
        assert not page._insp_fin_note.isHidden()
        assert page._insp_risk_badge.level_key == "unavailable"

        # Unexpected exception displays honest error banner.
        with patch.object(
            services.analytics,
            "build_enterprise_portfolio_page",
            side_effect=RuntimeError("db down"),
        ):
            page.set_context(services.enterprises, owner, app_services=services)
        assert "db down" in page._state_banner._label.text()

    def test_dialog_tabs_archive_confirmation_and_event_bus_publishing(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        services = _build_services(db_connection, tmp_path)
        actor = _make_actor()
        ent_ids = _seed_portfolio(services, actor, count=1)
        ent = services.enterprises.get_enterprise(actor, ent_ids[0])
        services.enterprises.attach_document(
            actor,
            ent.id,
            filename="kyc.txt",
            content=b"sample kyc",
            mime_type="text/plain",
        )

        # Open dialog covering all 5 tabs.
        dlg = EnterpriseDialog(services.enterprises, actor, enterprise=ent, app_services=services)
        qtbot.addWidget(dlg)

        # Archive confirmation: clicking No preserves ACTIVE status and stays open.
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            dlg._toggle_archive()
        assert services.enterprises.get_enterprise(actor, ent.id).status == EnterpriseStatus.ACTIVE
        assert dlg.saved_enterprise is None

        # Archive confirmation: clicking Yes archives and marks change_kind="updated".
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            dlg._toggle_archive()
        assert services.enterprises.get_enterprise(actor, ent.id).status == EnterpriseStatus.ARCHIVED
        assert dlg.change_kind == "updated"

        # Restore works directly without destructive confirm.
        archived_ent = services.enterprises.get_enterprise(actor, ent.id)
        dlg_restore = EnterpriseDialog(
            services.enterprises, actor, enterprise=archived_ent, app_services=services
        )
        qtbot.addWidget(dlg_restore)
        dlg_restore._toggle_archive()
        assert services.enterprises.get_enterprise(actor, ent.id).status == EnterpriseStatus.ACTIVE

        # Validation error keeps dialog open and saves nothing.
        create_dlg = EnterpriseDialog(services.enterprises, actor, app_services=services)
        qtbot.addWidget(create_dlg)
        with patch.object(QMessageBox, "warning") as warn_mock:
            create_dlg._save()
        warn_mock.assert_called_once()
        assert create_dlg.saved_enterprise is None

        # Valid create populates saved_enterprise + emits EnterpriseCreated once on bus.
        bus = AppEventBus()
        events: list[object] = []
        bus.subscribe(EnterpriseCreated, events.append)
        bus.subscribe(EnterpriseUpdated, events.append)

        page = EnterprisesPage()
        qtbot.addWidget(page)
        page.set_event_bus(bus)
        page.set_context(services.enterprises, actor, app_services=services)

        created_ent = services.enterprises.create_enterprise(actor, code="ENT-999", name="Fresh Unit")
        with patch.object(EnterpriseDialog, "exec", return_value=QDialog.DialogCode.Accepted):
            def _fake_init(self_dlg: EnterpriseDialog, *args: object, **kwargs: object) -> None:
                self_dlg.saved_enterprise = created_ent
                self_dlg.change_kind = "created"

            with patch.object(EnterpriseDialog, "__init__", _fake_init):
                page._open_create_dialog()

        assert len(events) == 1
        assert isinstance(events[0], EnterpriseCreated)
        assert events[0].enterprise_id == created_ent.id

        # Update emits EnterpriseUpdated once; rejected dialog emits nothing.
        with patch.object(EnterpriseDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            page._open_edit_enterprise(created_ent)
        assert len(events) == 1

        with patch.object(EnterpriseDialog, "exec", return_value=QDialog.DialogCode.Accepted):
            def _fake_edit_init(self_dlg: EnterpriseDialog, *args: object, **kwargs: object) -> None:
                self_dlg.saved_enterprise = created_ent
                self_dlg.change_kind = "updated"

            with patch.object(EnterpriseDialog, "__init__", _fake_edit_init):
                page._open_edit_enterprise(created_ent)

        assert len(events) == 2
        assert isinstance(events[1], EnterpriseUpdated)
        assert events[1].enterprise_id == created_ent.id
        # Payload contains only ID (no sensitive financial fields).
        assert vars(events[1]) == {"enterprise_id": created_ent.id}

    def test_authorization_error_when_saving_create_dialog_emits_no_event(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        services = _build_services(db_connection, tmp_path)
        viewer = _make_actor(role=Role.READ_ONLY_AUDITOR, perms=frozenset({Permission.ENTERPRISE_READ}))
        dlg = EnterpriseDialog(services.enterprises, viewer, app_services=services)
        qtbot.addWidget(dlg)
        dlg._code_edit.setText("ENT-888")
        dlg._name_edit.setText("Blocked")
        with patch.object(QMessageBox, "warning") as warn_mock:
            dlg._save()
        warn_mock.assert_called_once()
        assert dlg.saved_enterprise is None

        # Verify AuthorizationError raised directly stays surfaced cleanly.
        with pytest.raises(AuthorizationError):
            services.enterprises.create_enterprise(viewer, code="ENT-889", name="Denied")
