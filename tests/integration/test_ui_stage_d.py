"""UI integration tests for Stage D: Forecasting, Risk, Analytics, and Reports."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import AuthenticatedContext, Permission, Role
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.security import InMemorySecretStore, KeyManager
from gramcred.presentation.bootstrap_flow import build_services_for_connection
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.design_system.tokens import DARK_PALETTE, LIGHT_PALETTE
from gramcred.presentation.main_window import MainWindow
from gramcred.presentation.pages.analytics import AnalyticsPage

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from gramcred.infrastructure.config import AppConfig
    from gramcred.presentation.services import AppServices


def _build_window(
    qtbot: QtBot,
    db_connection: sqlite3.Connection,
    test_config: AppConfig,
    tmp_path: Path,
) -> tuple[MainWindow, AppServices, AuthenticatedContext]:
    initialize_schema(db_connection)
    store = InMemorySecretStore()
    km = KeyManager(tmp_path / "keys", store, kdf_time_cost=1, kdf_memory_cost=8192, kdf_parallelism=1)
    km.initialize()
    services, dev_id = build_services_for_connection(
        db_connection, data_dir=tmp_path, secret_store=store, key_manager=km
    )
    services.auth.create_user(
        username="owner",
        display_name="Priya Sharma",
        password="OwnerPassword123!",
        roles=frozenset({Role.OWNER}),
    )
    actor = services.auth.authenticate(
        username="owner", password="OwnerPassword123!", device_id=dev_id
    ).context
    win = MainWindow(config=test_config, theme=ThemeEngine(mode=ThemeMode.LIGHT))
    qtbot.addWidget(win)
    win.bind_services(services, actor)
    return win, services, actor


@pytest.mark.ui
class TestStageDPages:
    """Covers real data, filters, exports, RBAC, empty states, and themes."""

    def test_stage_d_end_to_end_workflows_and_themes(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        test_config: AppConfig,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        info_calls: list[tuple[str, str]] = []
        warn_calls: list[tuple[str, str]] = []
        monkeypatch.setattr(QMessageBox, "information", lambda _p, t, m: info_calls.append((t, m)))
        monkeypatch.setattr(QMessageBox, "warning", lambda _p, t, m: warn_calls.append((t, m)))

        win, services, actor = _build_window(qtbot, db_connection, test_config, tmp_path)

        # Analytics replaces PlaceholderPage!
        assert isinstance(win._analytics_page, AnalyticsPage)
        assert win._content_stack.widget(win._page_indices["analytics"]) is win._analytics_page

        # Empty states initially
        assert not win._forecasting_page._empty.isHidden()
        assert not win._risk_page._empty.isHidden()
        assert not win._analytics_page._empty.isHidden()
        assert not win._reports_page._empty.isHidden()

        # Seed two enterprises with multi-month data + loan
        e1 = services.enterprises.create_enterprise(actor, code="SD-1", name="Alpha Dairy", sector="Dairy")
        e2 = services.enterprises.create_enterprise(actor, code="SD-2", name="Beta Spices", sector="Spices")
        a1 = services.financials.create_account(actor, enterprise_id=e1.id, name="Cash", account_type=AccountType.CASH)
        a2 = services.financials.create_account(actor, enterprise_id=e2.id, name="Bank", account_type=AccountType.BANK)

        for day, typ, amt, cat in [
            ("2026-08-10", TransactionType.INCOME, "40000.00", "Milk"),
            ("2026-08-20", TransactionType.EXPENSE, "15000.00", "Feed"),
            ("2026-09-10", TransactionType.INCOME, "45000.00", "Milk"),
            ("2026-09-20", TransactionType.EXPENSE, "18000.00", "Feed"),
            ("2026-10-10", TransactionType.INCOME, "50000.00", "Milk"),
            ("2026-10-20", TransactionType.EXPENSE, "20000.00", ""),  # triggers MISSING_CATEGORY QA warning
            ("2026-08-01", TransactionType.LOAN_DISBURSEMENT, "10000.00", "Loan"),
        ]:
            services.financials.record_transaction(
                actor, enterprise_id=e1.id, account_id=a1.id, tx_type=typ, amount=amt, occurred_on=day, category=cat
            )
        services.financials.record_transaction(
            actor, enterprise_id=e2.id, account_id=a2.id, tx_type=TransactionType.INCOME,
            amount="10000.00", occurred_on="2026-10-05", category="Spices",
        )
        services.financials.record_transaction(
            actor, enterprise_id=e2.id, account_id=a2.id, tx_type=TransactionType.EXPENSE,
            amount="25000.00", occurred_on="2026-10-15", category="Equipment",
        )

        # ── Forecasting ──
        win._navigate_to("forecasting")
        fp = win._forecasting_page
        fp.refresh()
        for i in range(fp._enterprise_combo.count()):
            if fp._enterprise_combo.itemData(i) == e1.id:
                fp._enterprise_combo.setCurrentIndex(i)
                break
        # Select 6-month horizon
        for i in range(fp._horizon_combo.count()):
            if fp._horizon_combo.itemData(i) == 6:
                fp._horizon_combo.setCurrentIndex(i)
                break
        fp._run_forecast()
        qtbot.waitUntil(lambda: not fp.is_running, timeout=5000)
        assert fp._table.rowCount() == 6
        assert fp._history_list.count() == 1
        assert "6 Months" in fp._kpi_cards["horizon"]._value.text()

        # ── Risk ──
        win._navigate_to("risk")
        rp = win._risk_page
        rp.refresh()
        for ent_id in (e1.id, e2.id):
            for i in range(rp._enterprise_combo.count()):
                if rp._enterprise_combo.itemData(i) == ent_id:
                    rp._enterprise_combo.setCurrentIndex(i)
                    break
            rp._run_assessment()
            qtbot.waitUntil(lambda: not rp.is_running, timeout=5000)
        assert rp._comp_table.rowCount() == 2
        assert rp._factors_table.rowCount() >= 1
        # Verify zero raw "minor" integer leaks in observed evidence
        for row_idx in range(rp._factors_table.rowCount()):
            idx = rp._factors_table.model.index(row_idx, 4)
            cell_text = rp._factors_table.model.data(idx, Qt.ItemDataRole.DisplayRole)
            assert isinstance(cell_text, str)
            assert "minor" not in cell_text.lower()
        # Filter comparison table by Medium Risk (Beta Spices scores 60/100 without a loan)
        for i in range(rp._band_filter.count()):
            if rp._band_filter.itemData(i) == "medium":
                rp._band_filter.setCurrentIndex(i)
                break
        assert rp._comp_table.rowCount() == 1

        # ── Analytics ──
        win._navigate_to("analytics")
        ap = win._analytics_page
        ap._on_refresh()
        assert ap._empty.isHidden()
        assert ap._cat_table.rowCount() >= 3
        assert ap._loan_table.rowCount() == 1
        assert int(ap._kpi_cards["quality"]._value.text()) >= 1
        # Enterprise isolation filter updates KPIs
        for i in range(ap._ent_combo.count()):
            if ap._ent_combo.itemData(i) == e2.id:
                ap._ent_combo.setCurrentIndex(i)
                break
        assert "10,000.00" in ap._kpi_cards["income"]._value.text()

        # ── Reports ──
        win._navigate_to("reports")
        rep_page = win._reports_page
        rep_page._title_input.setText("Q4 Executive Snapshot")
        rep_page._generate_report()
        assert rep_page._table.rowCount() == 1
        assert "SHA:" in rep_page._sha_badge.text()
        rep_page._export("csv")
        rep_page._export("json")
        assert len(info_calls) == 2
        exports_dir = tmp_path / "exports"
        assert list(exports_dir.glob("report-*.csv"))
        assert list(exports_dir.glob("report-*.json"))

        # Theme toggling across all 4 pages without error
        for palette in (DARK_PALETTE, LIGHT_PALETTE):
            for pg in (fp, rp, ap, rep_page):
                pg.apply_theme(palette)

        # RBAC check: restricted actor gets Permission Denied warning on Report generation
        limited = AuthenticatedContext(
            session_id="s-d-limited",
            user_id=actor.user_id,
            username="limited",
            display_name="Limited",
            device_id=actor.device_id,
            roles=frozenset({Role.ENTERPRISE_USER}),
            permissions=frozenset({Permission.ENTERPRISE_READ}),
        )
        rep_page.bind(services, limited)
        rep_page._generate_report()
        assert any("Permission Denied" in title for title, _ in warn_calls)
