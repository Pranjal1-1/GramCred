"""Phase D6 final cross-phase integration, security, financial consistency, and shutdown tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QMessageBox

from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import AuthenticatedContext, Permission, Role
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.security import InMemorySecretStore, KeyManager
from gramcred.presentation.bootstrap_flow import build_services_for_connection
from gramcred.presentation.design_system.event_bus import (
    EnterpriseCreated,
    ForecastCreated,
    RiskAssessmentCompleted,
    TransactionRecorded,
    TransactionReversed,
    VaultStateChanged,
)
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.main_window import MainWindow

if TYPE_CHECKING:
    import sqlite3

    from pytestqt.qtbot import QtBot

    from gramcred.infrastructure.config import AppConfig
    from gramcred.presentation.services import AppServices


_ALL_12_PAGES: tuple[str, ...] = (
    "dashboard",
    "enterprises",
    "financials",
    "forecasting",
    "risk",
    "analytics",
    "reports",
    "documents",
    "knowledge",
    "ai",
    "admin",
    "settings",
)


def _setup_window(
    qtbot: QtBot,
    conn: sqlite3.Connection,
    cfg: AppConfig,
) -> tuple[MainWindow, AppServices, AuthenticatedContext]:
    initialize_schema(conn)
    store = InMemorySecretStore()
    km = KeyManager(cfg.data_dir / "keys", store, kdf_time_cost=1, kdf_memory_cost=8192, kdf_parallelism=1)
    km.initialize()
    services, dev_id = build_services_for_connection(
        conn, data_dir=cfg.data_dir, secret_store=store, key_manager=km
    )
    services.auth.create_user(
        username="d6owner",
        display_name="D6 Owner",
        password="D6-Strong-Password!",
        roles=frozenset({Role.OWNER}),
    )
    owner = services.auth.authenticate(
        username="d6owner", password="D6-Strong-Password!", device_id=dev_id
    ).context
    win = MainWindow(config=cfg, theme=ThemeEngine(mode=ThemeMode.LIGHT))
    qtbot.addWidget(win)
    win.bind_services(services, owner)
    return win, services, owner


def test_all_12_pages_lazy_binding_no_duplicates_and_deferred_theme(
    qtbot: QtBot,
    db_connection: sqlite3.Connection,
    test_config: AppConfig,
) -> None:
    win, _services, _owner = _setup_window(qtbot, db_connection, test_config)

    # Eager pages bound immediately; stack has exactly 12 unique widgets
    assert win._content_stack.count() == 12
    assert "dashboard" in win._router.bound_pages
    assert "settings" in win._router.bound_pages

    # Toggle theme while on dashboard -> hidden pages queued in _dirty_themes
    win._toggle_theme()
    assert win._theme.is_dark
    assert "risk" in win._router.dirty_themes

    widget_ids: dict[str, int] = {}
    for key in _ALL_12_PAGES:
        win._navigate_to(key)
        assert win._router.active_key == key
        assert key in win._router.bound_pages
        assert key not in win._router.dirty_themes
        widget_ids[key] = id(win._content_stack.currentWidget())

    # Revisiting every page reuses the exact same widget instance (zero duplicates)
    for key in _ALL_12_PAGES:
        win._navigate_to(key)
        assert id(win._content_stack.currentWidget()) == widget_ids[key]
    assert win._content_stack.count() == 12


def test_cross_page_financial_consistency_with_reversals_and_corrections(
    qtbot: QtBot,
    db_connection: sqlite3.Connection,
    test_config: AppConfig,
) -> None:
    win, services, owner = _setup_window(qtbot, db_connection, test_config)

    ent = services.enterprises.create_enterprise(owner, code="D6-01", name="Unified Co", sector="Dairy")
    acct = services.financials.create_account(
        owner, enterprise_id=ent.id, name="Main", account_type=AccountType.CASH
    )
    # Effective income = 10,000 + 2,500 (corrected from 5,000); reversed 3,000 excluded
    services.financials.record_transaction(
        owner, enterprise_id=ent.id, account_id=acct.id,
        tx_type=TransactionType.INCOME, amount="10000.00", occurred_on="2026-07-05", category="sales"
    )
    tx_rev = services.financials.record_transaction(
        owner, enterprise_id=ent.id, account_id=acct.id,
        tx_type=TransactionType.INCOME, amount="3000.00", occurred_on="2026-07-10", category="dup"
    )
    services.financials.reverse_transaction(owner, tx_rev.id, reason="Duplicate")
    tx_cor = services.financials.record_transaction(
        owner, enterprise_id=ent.id, account_id=acct.id,
        tx_type=TransactionType.INCOME, amount="5000.00", occurred_on="2026-08-05", category="sales"
    )
    services.financials.correct_transaction(
        owner, tx_cor.id, new_amount="2500.00", new_occurred_on="2026-08-05", reason="Invoice fix"
    )
    services.financials.record_transaction(
        owner, enterprise_id=ent.id, account_id=acct.id,
        tx_type=TransactionType.EXPENSE, amount="4000.00", occurred_on="2026-09-05", category="feed"
    )

    # Authoritative SQL summary (12,500 income, 4,000 expense, 8,500 net)
    summ = services.financials.get_summary(owner, ent.id)
    assert summ.total_income_minor == 1_250_000
    assert summ.total_expense_minor == 400_000
    assert summ.net_cash_flow_minor == 850_000

    # Dashboard matches
    win._dashboard_page.refresh()
    assert "12,500.00" in win._dashboard_page._cards["total_income"]._value.text()
    assert "4,000.00" in win._dashboard_page._cards["total_expense"]._value.text()
    assert "8,500.00" in win._dashboard_page._cards["net_cash_flow"]._value.text()

    # Financials matches
    win._navigate_to("financials")
    assert "12,500.00" in win._financials_page._kpi_cards["income"]._value.text()
    assert "4,000.00" in win._financials_page._kpi_cards["expense"]._value.text()
    assert "8,500.00" in win._financials_page._kpi_cards["net"]._value.text()

    # Forecasting SQL monthly buckets match (Jul=+10000, Aug=+2500, Sep=-4000)
    buckets = services.financials.get_monthly_flows(owner, ent.id, currency="INR", max_months=12)
    assert [(b.period, b.income_minor - b.expense_minor) for b in buckets] == [
        ("2026-07", 1_000_000),
        ("2026-08", 250_000),
        ("2026-09", -400_000),
    ]

    # Risk portfolio overview matches
    win._navigate_to("risk")
    win._risk_page._run_assessment()
    qtbot.waitUntil(lambda: not win._risk_page.is_running, timeout=5000)
    row = win._risk_page._comp_table.row_at_view(0)
    assert row is not None
    assert row.net_cash_flow_minor == 850_000


def test_event_bus_invalidation_dedupe_and_no_sensitive_payloads(
    qtbot: QtBot,
    db_connection: sqlite3.Connection,
    test_config: AppConfig,
) -> None:
    win, _services, _owner = _setup_window(qtbot, db_connection, test_config)
    bus = win._event_bus

    # Visit pages so they are marked bound
    for key in ("enterprises", "financials", "forecasting", "risk"):
        win._navigate_to(key)

    win._navigate_to("settings")
    for evt in (
        EnterpriseCreated("e-1"),
        TransactionRecorded("e-1", "t-1"),
        TransactionReversed("e-1", "t-2"),
        ForecastCreated("e-1", "f-1"),
        RiskAssessmentCompleted("e-1", "r-1"),
        VaultStateChanged(ok=True, message="Saved"),
    ):
        assert bus.publish(evt) is True
        # Events carry only IDs/flags, never monetary amounts or keys
        assert "amount" not in repr(evt).lower()
        assert "password" not in repr(evt).lower()
        assert "secret" not in repr(evt).lower()

    assert {"dashboard", "enterprises", "financials", "forecasting", "risk"}.issubset(
        win._router.dirty_pages
    )


def test_shutdown_vault_flush_failure_keep_open_resumes_executors(
    qtbot: QtBot,
    db_connection: sqlite3.Connection,
    test_config: AppConfig,
    monkeypatch: object,
) -> None:
    import pytest

    mp = monkeypatch
    assert isinstance(mp, pytest.MonkeyPatch)
    win, _services, _owner = _setup_window(qtbot, db_connection, test_config)
    calls = [0]

    def _flaky_flush() -> bool:
        calls[0] += 1
        if calls[0] == 1:
            raise OSError("Simulated disk full")
        return True

    win.set_vault_flush_callback(_flaky_flush)
    mp.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Yes)

    # First close fails flush; user keeps app open -> executors resume cleanly!
    win.close()
    assert calls[0] == 1
    assert win._db_executor.state.value == "running"
    assert not win._task_runner.is_closed

    # Subsequent close succeeds and shuts down both executors permanently
    win.close()
    assert calls[0] == 2
    assert win._db_executor.state.value == "closed"
    assert win._task_runner.is_closed


def test_rbac_restricted_context_clears_data_across_core_pages(
    qtbot: QtBot,
    db_connection: sqlite3.Connection,
    test_config: AppConfig,
) -> None:
    win, services, owner = _setup_window(qtbot, db_connection, test_config)
    ent = services.enterprises.create_enterprise(owner, code="SEC-1", name="Private Co", sector="Dairy")
    acct = services.financials.create_account(
        owner, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
    )
    services.financials.record_transaction(
        owner, enterprise_id=ent.id, account_id=acct.id,
        tx_type=TransactionType.INCOME, amount="99000.00", occurred_on="2026-09-01", category="secret"
    )
    restricted = AuthenticatedContext(
        session_id="ro",
        user_id="ro",
        username="ro",
        display_name="Read Only",
        device_id="ro",
        roles=frozenset({Role.READ_ONLY_AUDITOR}),
        permissions=frozenset({Permission.ENTERPRISE_READ}),
    )
    win.bind_services(services, restricted)
    win._navigate_to("financials")
    assert win._financials_page._table.rowCount() == 0
    assert "99,000.00" not in win._financials_page._kpi_cards["income"]._value.text()
    win._navigate_to("forecasting")
    assert win._forecasting_page._table.rowCount() == 0
    assert not win._forecasting_page._run_btn.isEnabled()
    win._navigate_to("risk")
    assert win._risk_page._comp_table.rowCount() == 0
    assert not win._risk_page._assess_btn.isEnabled()
