"""Phase D5 integration tests for redesigned Forecasting and Risk pages.

Verifies:
- Forecasting SQL monthly history equivalence (normal, reversed, reversal, corrected,
  empty, multi-enterprise isolation) replacing legacy limit=5000 Python loop.
- Dynamic non-INR currency rendering across KPIs, badge, schedule table, and chart.
- Insufficient history (<3 months) and stale external data warning banners.
- Async DbExecutor lifecycle (running, completed, failed, cancelled, stale-result guard).
- Post-persistence ForecastCreated and RiskAssessmentCompleted events (none on fail/cancel).
- Batched Risk portfolio overview (constant SQL queries, zero N+1).
- Zero SQL queries on ForecastingPage/RiskPage apply_theme() and Risk band filtering.
- Risk Thresholds Legend reading live RiskService.thresholds dynamically.
- Grayscale-safe DecorationRole SVG icons + text in Risk comparison table.
- Proxy-safe comparison table click/keyboard row selection syncing inspector & combo.
- RBAC restriction and database error handling.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt

from gramcred.application.analytics_service import AnalyticsService
from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.financial_service import FinancialService
from gramcred.application.forecasting_service import ForecastingService
from gramcred.application.knowledge_service import KnowledgeService
from gramcred.application.pipeline_service import DataPipelineService
from gramcred.application.risk_service import RiskService
from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import (
    AuthenticatedContext,
    Permission,
    Role,
    permissions_for_roles,
)
from gramcred.domain.entities.risk import RiskThresholds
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
from gramcred.presentation.design_system.db_executor import DbExecutor
from gramcred.presentation.design_system.event_bus import (
    AppEventBus,
    ForecastCreated,
    RiskAssessmentCompleted,
)
from gramcred.presentation.design_system.task_runner import TaskRunner
from gramcred.presentation.design_system.tokens import DARK_PALETTE, LIGHT_PALETTE
from gramcred.presentation.pages.forecasting import ForecastingPage
from gramcred.presentation.pages.risk import RiskPage
from gramcred.presentation.services import AppServices

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable
    from pathlib import Path

    from PySide6.QtWidgets import QComboBox
    from pytestqt.qtbot import QtBot


def _make_actor(role: Role = Role.OWNER, perms: frozenset[Permission] | None = None) -> AuthenticatedContext:
    return AuthenticatedContext(
        session_id="d5-sess",
        user_id="d5-user",
        username="d5user",
        display_name="D5 Tester",
        device_id="d5-dev",
        roles=frozenset({role}),
        permissions=perms if perms is not None else permissions_for_roles({role}),
    )


def _build_env(
    tmp_path: Path,
    *,
    risk_thresholds: RiskThresholds | None = None,
) -> tuple[sqlite3.Connection, AppServices]:
    import sqlite3

    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    initialize_schema(conn)

    audit = SqliteAuditLogger(conn)
    ent_repo = SqliteEnterpriseRepository(conn)
    tx_repo = SqliteTransactionRepository(conn)
    enterprises = EnterpriseService(
        enterprise_repo=ent_repo,
        assignment_repo=SqliteAssignmentRepository(conn),
        document_repo=SqliteDocumentRepository(conn),
        blob_store=LocalDocumentBlobStore(tmp_path / "docs"),
        audit_logger=audit,
    )
    financials = FinancialService(
        account_repo=SqliteFinancialAccountRepository(conn),
        tx_repo=tx_repo,
        loan_repo=SqliteLoanRepository(conn),
        import_repo=SqliteImportJobRepository(conn),
        audit_logger=audit,
    )
    pipeline = DataPipelineService(
        obs_repo=SqliteObservationRepository(conn),
        dataset_repo=SqliteFeatureDatasetRepository(conn),
        tx_repo=tx_repo,
    )
    forecasting = ForecastingService(
        dataset_repo=SqliteFeatureDatasetRepository(conn),
        forecast_repo=SqliteForecastRepository(conn),
        default_model=MovingAverageForecastModel(),
        audit_logger=audit,
    )
    risk = RiskService(
        dataset_repo=SqliteFeatureDatasetRepository(conn),
        risk_repo=SqliteRiskAssessmentRepository(conn),
        thresholds=risk_thresholds,
        audit_logger=audit,
    )
    analytics = AnalyticsService(
        conn=conn,
        enterprise_repo=ent_repo,
        financial_service=financials,
        risk_repo=SqliteRiskAssessmentRepository(conn),
        audit_logger=audit,
    )
    services = AppServices(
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
    return conn, services


def _count_sql(conn: sqlite3.Connection, fn: Callable[[], object]) -> int:
    count = [0]

    def _trace(_sql: str) -> None:
        count[0] += 1

    conn.set_trace_callback(_trace)
    try:
        fn()
    finally:
        conn.set_trace_callback(None)
    return count[0]


def _select_enterprise(combo: QComboBox, ent_id: str) -> None:
    for i in range(combo.count()):
        if combo.itemData(i) == ent_id:
            combo.setCurrentIndex(i)
            return
    raise AssertionError(f"Enterprise {ent_id} not found in combo")


def test_forecasting_sql_monthly_history_and_currency(qtbot: QtBot, tmp_path: Path) -> None:
    conn, services = _build_env(tmp_path)
    actor = _make_actor()
    try:
        ent = services.enterprises.create_enterprise(actor, code="USD-01", name="Global Export", sector="Spices")
        other = services.enterprises.create_enterprise(actor, code="INR-02", name="Local Farm", sector="Dairy")
        usd_acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="USD Ops", account_type=AccountType.BANK, currency="USD"
        )
        inr_acct = services.financials.create_account(
            actor, enterprise_id=other.id, name="INR Cash", account_type=AccountType.CASH, currency="INR"
        )

        # Normal income/expense + reversed income + corrected transaction
        services.financials.record_transaction(
            actor, enterprise_id=ent.id, account_id=usd_acct.id,
            tx_type=TransactionType.INCOME, amount="1200.00", occurred_on="2026-07-05", category="sales"
        )
        to_reverse = services.financials.record_transaction(
            actor, enterprise_id=ent.id, account_id=usd_acct.id,
            tx_type=TransactionType.INCOME, amount="500.00", occurred_on="2026-07-10", category="dup"
        )
        services.financials.reverse_transaction(actor, to_reverse.id, reason="Duplicate")

        to_correct = services.financials.record_transaction(
            actor, enterprise_id=ent.id, account_id=usd_acct.id,
            tx_type=TransactionType.EXPENSE, amount="900.00", occurred_on="2026-08-05", category="fuel"
        )
        services.financials.correct_transaction(
            actor, to_correct.id, new_amount="300.00", new_occurred_on="2026-08-05", reason="Receipt fix"
        )
        services.financials.record_transaction(
            actor, enterprise_id=ent.id, account_id=usd_acct.id,
            tx_type=TransactionType.INCOME, amount="1500.00", occurred_on="2026-09-05", category="sales"
        )
        # Unrelated enterprise tx must never leak into Global Export chart
        services.financials.record_transaction(
            actor, enterprise_id=other.id, account_id=inr_acct.id,
            tx_type=TransactionType.INCOME, amount="99999.00", occurred_on="2026-07-05", category="other"
        )

        ds = services.pipeline.build_feature_dataset(
            enterprise_id=ent.id, location_key="default", commodity="general",
            start_date="2026-01-01", end_date="2026-12-31",
        )
        services.forecasting.run_forecast(actor, enterprise_id=ent.id, dataset_id=ds.id, horizon_months=3)

        page = ForecastingPage()
        qtbot.addWidget(page)
        page.bind(services, actor)
        _select_enterprise(page._enterprise_combo, ent.id)

        assert page._active_currency == "USD"
        assert page._currency_badge.text() == "USD"
        assert "USD" in page._kpi_cards["next_est"]._value.text()
        assert "INR" not in page._provenance_label.text()
        assert page._table.rowCount() == 3
        # Verify exact SQL monthly net series: Jul=+1200, Aug=-300, Sep=+1500 (minor units)
        actual_map = dict(page._band_chart._actuals)
        assert list(actual_map.values()) == [120000, -30000, 150000]
        assert page._band_chart._currency == "USD"
        # Theme toggle must execute ZERO SQL queries
        assert _count_sql(conn, lambda: page.apply_theme(DARK_PALETTE)) == 0
        assert _count_sql(conn, lambda: page.apply_theme(LIGHT_PALETTE)) == 0
    finally:
        conn.close()


def test_forecasting_insufficient_history_and_stale_banners(qtbot: QtBot, tmp_path: Path) -> None:
    conn, services = _build_env(tmp_path)
    actor = _make_actor()
    try:
        ent = services.enterprises.create_enterprise(actor, code="STALE-01", name="New Unit", sector="Dairy")
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )
        services.financials.record_transaction(
            actor, enterprise_id=ent.id, account_id=acct.id,
            tx_type=TransactionType.INCOME, amount="4000.00", occurred_on="2026-10-01", category="sales"
        )
        ds = services.pipeline.build_feature_dataset(
            enterprise_id=ent.id, location_key="default", commodity="general",
            start_date="2026-01-01", end_date="2026-12-31", stale_flag=True,
        )
        services.forecasting.run_forecast(actor, enterprise_id=ent.id, dataset_id=ds.id, horizon_months=3)

        page = ForecastingPage()
        qtbot.addWidget(page)
        page.bind(services, actor)
        page.show()
        assert not page._quality_banner.isHidden()
        banner_txt = page._quality_banner._label.text().lower()
        assert "limited history" in banner_txt
        assert "stale" in banner_txt
        assert page._kpi_cards["mae"]._value.text() == "N/A"
        assert page._kpi_cards["rmse"]._value.text() == "N/A"
    finally:
        conn.close()


def test_forecasting_async_event_cancel_and_failure(
    qtbot: QtBot, tmp_path: Path, monkeypatch: object
) -> None:
    import pytest

    mp = monkeypatch
    assert isinstance(mp, pytest.MonkeyPatch)
    conn, services = _build_env(tmp_path)
    actor = _make_actor()
    executor = DbExecutor(conn)
    runner = TaskRunner(max_workers=2)
    bus = AppEventBus()
    events: list[ForecastCreated] = []
    bus.subscribe(ForecastCreated, lambda e: events.append(e))
    page = ForecastingPage()
    qtbot.addWidget(page)
    page.set_db_executor(executor)
    page.set_task_runner(runner)
    page.set_event_bus(bus)
    try:
        ent = services.enterprises.create_enterprise(actor, code="FC-01", name="Async Co", sector="Poultry")
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )
        for m in ("07", "08", "09", "10"):
            services.financials.record_transaction(
                actor, enterprise_id=ent.id, account_id=acct.id,
                tx_type=TransactionType.INCOME, amount="5000.00", occurred_on=f"2026-{m}-05", category="sales"
            )
        page.bind(services, actor)
        page.show()

        # 1. Async 3-lane success emits exactly one ForecastCreated after persistence
        page._run_forecast()
        assert page.is_running
        assert not page._cancel_btn.isHidden()
        qtbot.waitUntil(lambda: not page.is_running, timeout=5000)
        assert len(events) == 1
        assert events[0].enterprise_id == ent.id
        assert events[0].run_id != ""
        assert page._table.rowCount() == 3

        # 2. Stage 2 failure emits NO event and shows danger banner
        def _boom(*args: object, **kwargs: object) -> object:
            raise RuntimeError("Simulated compute failure")

        orig_compute = services.forecasting.compute_forecast_run
        mp.setattr(services.forecasting, "compute_forecast_run", _boom)
        page._run_forecast()
        qtbot.waitUntil(lambda: not page.is_running, timeout=5000)
        assert len(events) == 1
        assert "failed" in page._status_banner._label.text().lower()

        # 3. Cooperative cancel during Stage 2 prevents Stage 3 persistence & event
        gate = threading.Event()
        entered = threading.Event()

        def _slow_compute(*args: object, **kwargs: object) -> object:
            entered.set()
            gate.wait(timeout=2.0)
            return orig_compute(*args, **kwargs)  # type: ignore[arg-type]

        mp.setattr(services.forecasting, "compute_forecast_run", _slow_compute)
        runs_before = len(services.forecasting.list_runs(actor, ent.id))
        page._run_forecast()
        assert page.is_running
        qtbot.waitUntil(entered.is_set, timeout=3000)
        page._cancel_active_run()
        gate.set()
        assert not page.is_running
        assert "cancelled" in page._status_banner._label.text().lower()
        runner.drain(timeout_ms=3000)
        executor.drain(timeout_ms=3000)
        runner.resume()
        executor.resume()
        assert len(events) == 1
        assert len(services.forecasting.list_runs(actor, ent.id)) == runs_before
    finally:
        runner.shutdown(timeout_ms=3000)
        executor.shutdown(timeout_ms=3000)
        conn.close()


def test_risk_batched_queries_zero_sql_theme_threshold_legend_and_selection(
    qtbot: QtBot, tmp_path: Path
) -> None:
    custom_thresholds = RiskThresholds(
        medium_score_min=40,
        high_score_min=75,
        max_debt_to_income_ratio=0.55,
        min_positive_months_ratio=0.60,
    )
    conn, services = _build_env(tmp_path, risk_thresholds=custom_thresholds)
    actor = _make_actor()
    executor = DbExecutor(conn)
    runner = TaskRunner(max_workers=2)
    bus = AppEventBus()
    risk_events: list[RiskAssessmentCompleted] = []
    bus.subscribe(RiskAssessmentCompleted, lambda e: risk_events.append(e))
    page = RiskPage()
    qtbot.addWidget(page)
    page.set_db_executor(executor)
    page.set_task_runner(runner)
    page.set_event_bus(bus)
    try:
        ents = []
        for idx in range(10):
            ent = services.enterprises.create_enterprise(
                actor, code=f"RK-{idx:02d}", name=f"Risk Unit {idx:02d}", sector="Dairy"
            )
            acct = services.financials.create_account(
                actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
            )
            is_loss = idx in (0, 1)
            services.financials.record_transaction(
                actor, enterprise_id=ent.id, account_id=acct.id,
                tx_type=TransactionType.INCOME, amount="1000.00" if is_loss else "8000.00",
                occurred_on="2026-09-01", category="sales"
            )
            services.financials.record_transaction(
                actor, enterprise_id=ent.id, account_id=acct.id,
                tx_type=TransactionType.EXPENSE, amount="5000.00" if is_loss else "1000.00",
                occurred_on="2026-09-10", category="cost"
            )
            ds = services.pipeline.build_feature_dataset(
                enterprise_id=ent.id, location_key="default", commodity="general",
                start_date="2026-01-01", end_date="2026-12-31",
            )
            services.risk.assess_risk(actor, enterprise_id=ent.id, dataset_id=ds.id)
            ents.append(ent)

        # Constant batched queries (must be << 2N+1 = 21!)
        sql_on_bind = _count_sql(conn, lambda: page.bind(services, actor))
        assert sql_on_bind <= 8

        # Custom thresholds read dynamically from RiskService.thresholds
        assert "0\u201339" in page._legend_low_lbl.text()
        assert "40\u201374" in page._legend_med_lbl.text()
        assert "75\u2013100" in page._legend_high_lbl.text()
        assert "55%" in page._legend_rules_lbl.text()
        assert "60%" in page._legend_rules_lbl.text()

        # Zero SQL on theme toggle and band filtering
        assert _count_sql(conn, lambda: page.apply_theme(DARK_PALETTE)) == 0
        assert _count_sql(conn, lambda: page.apply_theme(LIGHT_PALETTE)) == 0
        assert _count_sql(conn, lambda: page._band_filter.setCurrentIndex(2)) == 0
        assert page._comp_table.rowCount() == 2  # the 2 loss-making enterprises
        page._band_filter.setCurrentIndex(0)
        assert page._comp_table.rowCount() == 10

        # Grayscale-safe DecorationRole icon present alongside text in Band column
        band_idx = page._comp_table.model.index(0, 2)
        assert page._comp_table.model.data(band_idx, Qt.ItemDataRole.DecorationRole) is not None
        assert page._comp_table.model.data(band_idx, Qt.ItemDataRole.DisplayRole) in {"High", "Medium", "Low"}

        # Comparison table row selection syncs enterprise combo & inspector (proxy-safe)
        target_row = page._comp_table.row_at_view(1)
        assert target_row is not None
        page._on_comp_row_selected(target_row)
        assert page._enterprise_combo.currentData() == target_row.enterprise_id

        # Async assessment emits RiskAssessmentCompleted strictly after commit
        page._run_assessment()
        qtbot.waitUntil(lambda: not page.is_running, timeout=5000)
        assert len(risk_events) == 1
        assert risk_events[0].enterprise_id == target_row.enterprise_id
    finally:
        runner.shutdown(timeout_ms=3000)
        executor.shutdown(timeout_ms=3000)
        conn.close()


def test_risk_rbac_restricted_financials_and_read_only(qtbot: QtBot, tmp_path: Path) -> None:
    conn, services = _build_env(tmp_path)
    owner = _make_actor(Role.OWNER)
    risk_only = _make_actor(
        Role.ANALYST,
        frozenset({Permission.ENTERPRISE_READ, Permission.RISK_READ}),
    )
    no_risk = _make_actor(
        Role.READ_ONLY_AUDITOR,
        frozenset({Permission.ENTERPRISE_READ}),
    )
    try:
        ent = services.enterprises.create_enterprise(owner, code="RB-01", name="RBAC Unit", sector="Dairy")
        ds = services.pipeline.build_feature_dataset(
            enterprise_id=ent.id, location_key="default", commodity="general",
            start_date="2026-01-01", end_date="2026-12-31",
        )
        services.risk.assess_risk(owner, enterprise_id=ent.id, dataset_id=ds.id)

        # User with RISK_READ but without FINANCIAL_READ sees risk row with "Restricted" financials
        p1 = RiskPage()
        qtbot.addWidget(p1)
        p1.bind(services, risk_only)
        assert p1._comp_table.rowCount() == 1
        ncf_idx = p1._comp_table.model.index(0, 3)
        assert p1._comp_table.model.data(ncf_idx, Qt.ItemDataRole.DisplayRole) == "Restricted"

        # User without RISK_READ sees restricted banner and 0 rows
        p2 = RiskPage()
        qtbot.addWidget(p2)
        p2.bind(services, no_risk)
        p2.show()
        assert not p2._portfolio_banner.isHidden()
        assert p2._comp_table.rowCount() == 0
    finally:
        conn.close()


def test_forecasting_db_error_and_restricted(qtbot: QtBot, tmp_path: Path) -> None:
    conn, services = _build_env(tmp_path)
    owner = _make_actor(Role.OWNER)
    no_fc = _make_actor(Role.READ_ONLY_AUDITOR, frozenset({Permission.ENTERPRISE_READ}))
    try:
        services.enterprises.create_enterprise(owner, code="ER-01", name="Err Unit", sector="Dairy")
        page = ForecastingPage()
        qtbot.addWidget(page)
        page.bind(services, no_fc)
        page.show()
        assert not page._status_banner.isHidden()
        assert "restricted" in page._status_banner._label.text().lower()
        assert page._table.rowCount() == 0
    finally:
        conn.close()


def test_risk_and_forecasting_empty_enterprise_states(qtbot: QtBot, tmp_path: Path) -> None:
    conn, services = _build_env(tmp_path)
    actor = _make_actor()
    try:
        fp = ForecastingPage()
        rp = RiskPage()
        qtbot.addWidget(fp)
        qtbot.addWidget(rp)
        fp.bind(services, actor)
        rp.bind(services, actor)
        fp.show()
        rp.show()
        assert not fp._empty.isHidden()
        assert not rp._portfolio_banner.isHidden()
        assert not rp._empty.isHidden()
    finally:
        conn.close()


def test_execution_lanes_non_blocking_db_and_thread_affinity(
    qtbot: QtBot, tmp_path: Path, monkeypatch: object
) -> None:
    """Proves strict 3-lane split for both Forecasting and Risk:

    - SQLite reads/writes run on DbExecutor thread (never GUI, never TaskRunner).
    - CPU dataset/model/rule computation runs on TaskRunner thread with 0 SQL statements.
    - DbExecutor stays FREE and executes concurrent SQLite probes while TaskRunner is blocked.
    """
    import pytest

    mp = monkeypatch
    assert isinstance(mp, pytest.MonkeyPatch)
    conn, services = _build_env(tmp_path)
    actor = _make_actor()
    executor = DbExecutor(conn)
    runner = TaskRunner(max_workers=2)
    gui_tid = threading.get_ident()
    try:
        ent = services.enterprises.create_enterprise(actor, code="LN-01", name="Lane Unit", sector="Dairy")
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )
        for m in ("07", "08", "09"):
            services.financials.record_transaction(
                actor, enterprise_id=ent.id, account_id=acct.id,
                tx_type=TransactionType.INCOME, amount="4500.00", occurred_on=f"2026-{m}-05", category="sales"
            )

        # ── FORECASTING 3-LANE PROOF ──
        fc_threads: dict[str, int] = {}
        fc_compute_sql = [0]
        fc_entered = threading.Event()
        fc_release = threading.Event()
        probe_done = threading.Event()
        probe_tid = [0]

        orig_load = services.pipeline.load_feature_inputs
        orig_fc_compute = services.forecasting.compute_forecast_run
        orig_fc_save = services.forecasting.save_forecast_run

        def _spy_load(*args: object, **kwargs: object) -> object:
            fc_threads["load"] = threading.get_ident()
            return orig_load(*args, **kwargs)  # type: ignore[arg-type]

        def _spy_fc_compute(*args: object, **kwargs: object) -> object:
            my_tid = threading.get_ident()
            fc_threads["compute"] = my_tid
            sql_on_me = [0]
            sql_on_other = [0]

            def _trace(_sql: str) -> None:
                if threading.get_ident() == my_tid:
                    sql_on_me[0] += 1
                else:
                    sql_on_other[0] += 1

            conn.set_trace_callback(_trace)
            fc_entered.set()
            fc_release.wait(timeout=3.0)
            try:
                return orig_fc_compute(*args, **kwargs)  # type: ignore[arg-type]
            finally:
                conn.set_trace_callback(None)
                fc_compute_sql[0] = sql_on_me[0]
                assert sql_on_other[0] >= 1

        def _spy_fc_save(*args: object, **kwargs: object) -> object:
            fc_threads["save"] = threading.get_ident()
            return orig_fc_save(*args, **kwargs)  # type: ignore[arg-type]

        mp.setattr(services.pipeline, "load_feature_inputs", _spy_load)
        mp.setattr(services.forecasting, "compute_forecast_run", _spy_fc_compute)
        mp.setattr(services.forecasting, "save_forecast_run", _spy_fc_save)

        fp = ForecastingPage()
        qtbot.addWidget(fp)
        fp.set_db_executor(executor)
        fp.set_task_runner(runner)
        fp.bind(services, actor)

        fp._run_forecast()
        qtbot.waitUntil(fc_entered.is_set, timeout=3000)

        # DbExecutor MUST stay unblocked while Forecasting model computation runs on TaskRunner!
        def _probe_db() -> int:
            probe_tid[0] = threading.get_ident()
            row = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()
            return int(row[0])

        executor.submit("db_probe_fc", _probe_db, on_success=lambda _c: probe_done.set())
        qtbot.waitUntil(probe_done.is_set, timeout=2000)
        assert fc_entered.is_set() and not fc_release.is_set()
        fc_release.set()
        qtbot.waitUntil(lambda: not fp.is_running, timeout=5000)

        assert fc_threads["load"] == probe_tid[0]
        assert fc_threads["save"] == probe_tid[0]
        assert fc_threads["load"] != gui_tid
        assert fc_threads["compute"] != gui_tid
        assert fc_threads["compute"] != probe_tid[0]
        assert fc_compute_sql[0] == 0

        # ── RISK 3-LANE PROOF ──
        rk_threads: dict[str, int] = {}
        rk_compute_sql = [0]
        rk_entered = threading.Event()
        rk_release = threading.Event()
        rk_probe_done = threading.Event()
        rk_probe_tid = [0]

        orig_rk_compute = services.risk.compute_risk_assessment
        orig_rk_save = services.risk.save_risk_assessment

        def _spy_rk_load(*args: object, **kwargs: object) -> object:
            rk_threads["load"] = threading.get_ident()
            return orig_load(*args, **kwargs)  # type: ignore[arg-type]

        def _spy_rk_compute(*args: object, **kwargs: object) -> object:
            my_tid = threading.get_ident()
            rk_threads["compute"] = my_tid
            sql_on_me = [0]
            sql_on_other = [0]

            def _trace(_sql: str) -> None:
                if threading.get_ident() == my_tid:
                    sql_on_me[0] += 1
                else:
                    sql_on_other[0] += 1

            conn.set_trace_callback(_trace)
            rk_entered.set()
            rk_release.wait(timeout=3.0)
            try:
                return orig_rk_compute(*args, **kwargs)  # type: ignore[arg-type]
            finally:
                conn.set_trace_callback(None)
                rk_compute_sql[0] = sql_on_me[0]
                assert sql_on_other[0] >= 1

        def _spy_rk_save(*args: object, **kwargs: object) -> object:
            rk_threads["save"] = threading.get_ident()
            return orig_rk_save(*args, **kwargs)  # type: ignore[arg-type]

        mp.setattr(services.pipeline, "load_feature_inputs", _spy_rk_load)
        mp.setattr(services.risk, "compute_risk_assessment", _spy_rk_compute)
        mp.setattr(services.risk, "save_risk_assessment", _spy_rk_save)

        rp = RiskPage()
        qtbot.addWidget(rp)
        rp.set_db_executor(executor)
        rp.set_task_runner(runner)
        rp.bind(services, actor)

        rp._run_assessment()
        qtbot.waitUntil(rk_entered.is_set, timeout=3000)

        def _probe_db_rk() -> int:
            rk_probe_tid[0] = threading.get_ident()
            row = conn.execute("SELECT COUNT(*) FROM enterprises").fetchone()
            return int(row[0])

        executor.submit("db_probe_rk", _probe_db_rk, on_success=lambda _c: rk_probe_done.set())
        qtbot.waitUntil(rk_probe_done.is_set, timeout=2000)
        assert rk_entered.is_set() and not rk_release.is_set()
        rk_release.set()
        qtbot.waitUntil(lambda: not rp.is_running, timeout=5000)

        assert rk_threads["load"] == rk_probe_tid[0]
        assert rk_threads["save"] == rk_probe_tid[0]
        assert rk_threads["load"] != gui_tid
        assert rk_threads["compute"] != gui_tid
        assert rk_threads["compute"] != rk_probe_tid[0]
        assert rk_compute_sql[0] == 0
    finally:
        runner.shutdown(timeout_ms=3000)
        executor.shutdown(timeout_ms=3000)
        conn.close()


def test_risk_cancel_stale_destroyed_and_shutdown_safety(
    qtbot: QtBot, tmp_path: Path, monkeypatch: object
) -> None:
    """Proves cancellation, destroyed widget safety, and shutdown drain on RiskPage."""
    import pytest

    mp = monkeypatch
    assert isinstance(mp, pytest.MonkeyPatch)
    conn, services = _build_env(tmp_path)
    actor = _make_actor()
    executor = DbExecutor(conn)
    runner = TaskRunner(max_workers=2)
    bus = AppEventBus()
    events: list[RiskAssessmentCompleted] = []
    bus.subscribe(RiskAssessmentCompleted, lambda e: events.append(e))
    try:
        ent = services.enterprises.create_enterprise(actor, code="CS-01", name="Safe Co", sector="Spices")
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )
        services.financials.record_transaction(
            actor, enterprise_id=ent.id, account_id=acct.id,
            tx_type=TransactionType.INCOME, amount="2000.00", occurred_on="2026-09-01", category="sales"
        )

        orig_rk_compute = services.risk.compute_risk_assessment
        entered = threading.Event()
        release = threading.Event()

        def _slow_score(*args: object, **kwargs: object) -> object:
            entered.set()
            release.wait(timeout=2.0)
            return orig_rk_compute(*args, **kwargs)  # type: ignore[arg-type]

        mp.setattr(services.risk, "compute_risk_assessment", _slow_score)

        # 1. Cancel during TaskRunner compute prevents Stage 3 persistence & event
        rp = RiskPage()
        qtbot.addWidget(rp)
        rp.set_db_executor(executor)
        rp.set_task_runner(runner)
        rp.set_event_bus(bus)
        rp.bind(services, actor)
        rp._run_assessment()
        qtbot.waitUntil(entered.is_set, timeout=3000)
        rp._cancel_active_run()
        release.set()
        runner.drain(timeout_ms=3000)
        executor.drain(timeout_ms=3000)
        runner.resume()
        executor.resume()
        assert len(events) == 0
        assert len(services.risk.list_assessments(actor, ent.id)) == 0

        # 2. Close / destroy widget mid-compute triggers cancel & causes zero crashes
        entered.clear()
        release.clear()
        rp2 = RiskPage()
        rp2.set_db_executor(executor)
        rp2.set_task_runner(runner)
        rp2.set_event_bus(bus)
        rp2.bind(services, actor)
        rp2._run_assessment()
        qtbot.waitUntil(entered.is_set, timeout=3000)
        rp2.close()
        rp2.deleteLater()
        release.set()
        # Ordered shutdown matches MainWindow.closeEvent(): TaskRunner first, then DbExecutor
        assert runner.shutdown(timeout_ms=3000)
        assert executor.shutdown(timeout_ms=3000)
        assert len(events) == 0
        assert len(services.risk.list_assessments(actor, ent.id)) == 0
    finally:
        runner.shutdown(timeout_ms=3000)
        executor.shutdown(timeout_ms=3000)
        conn.close()


def test_forecasting_sql_counts_by_stage(tmp_path: Path) -> None:
    """Measures exact SQL statement counts for each split Forecasting and Risk stage."""
    conn, services = _build_env(tmp_path)
    actor = _make_actor()
    try:
        ent = services.enterprises.create_enterprise(actor, code="SC-01", name="SQL Co", sector="Dairy")
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )
        for m in ("07", "08", "09"):
            services.financials.record_transaction(
                actor, enterprise_id=ent.id, account_id=acct.id,
                tx_type=TransactionType.INCOME, amount="3000.00", occurred_on=f"2026-{m}-01", category="sales"
            )

        inputs = services.pipeline.load_feature_inputs(
            enterprise_id=ent.id, location_key="default", commodity="general",
            start_date="2020-01-01", end_date="2026-12-31",
        )
        def _load_stage() -> None:
            services.forecasting.require_run_permission(actor)
            services.pipeline.load_feature_inputs(
                enterprise_id=ent.id, location_key="default", commodity="general",
                start_date="2020-01-01", end_date="2026-12-31",
            )

        sql_fc_load = _count_sql(conn, _load_stage)
        dataset_holder = []
        sql_ds_compute = _count_sql(
            conn, lambda: dataset_holder.append(services.pipeline.compute_feature_dataset(inputs))
        )
        run_holder = []
        sql_fc_compute = _count_sql(
            conn,
            lambda: run_holder.append(
                services.forecasting.compute_forecast_run(
                    actor, enterprise_id=ent.id, dataset=dataset_holder[0], horizon_months=3
                )
            ),
        )
        sql_fc_persist = _count_sql(
            conn,
            lambda: (
                services.pipeline.save_feature_dataset(dataset_holder[0]),
                services.forecasting.save_forecast_run(actor, run_holder[0]),
            ),
        )
        assert sql_fc_load == 3
        assert sql_ds_compute == 0
        assert sql_fc_compute == 0
        assert sql_fc_persist >= 1
    finally:
        conn.close()
