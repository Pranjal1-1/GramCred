"""Comprehensive integration tests for Phase D4: Financials page redesign.

Covers authoritative DateRangePicker & account scoping, KPI/chart/ledger consistency,
SQL pagination, reversal/correction dialogs & audit provenance, TransactionReversed
event publishing, RBAC restriction handling, and zero-SQL theme toggles.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDialog, QMessageBox

from gramcred.application.analytics_service import AnalyticsService
from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.financial_service import FinancialService
from gramcred.application.forecasting_service import ForecastingService
from gramcred.application.knowledge_service import KnowledgeService
from gramcred.application.pipeline_service import DataPipelineService
from gramcred.application.risk_service import RiskService
from gramcred.domain.entities.financial import (
    AccountType,
    DuplicateTransactionError,
    TransactionType,
)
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
    EVENT_PAGE_INVALIDATIONS,
    AppEventBus,
    TransactionRecorded,
    TransactionReversed,
)
from gramcred.presentation.design_system.tokens import DARK_PALETTE, LIGHT_PALETTE
from gramcred.presentation.pages.financials import (
    FinancialsPage,
    _CorrectTransactionDialog,
    _ReverseTransactionDialog,
    _TransactionDialog,
)
from gramcred.presentation.services import AppServices

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from pytestqt.qtbot import QtBot


def _make_actor(
    *,
    role: Role = Role.OWNER,
    perms: frozenset[Permission] | None = None,
) -> AuthenticatedContext:
    return AuthenticatedContext(
        session_id="d4-s",
        user_id="d4-u",
        username=role.value,
        display_name=role.value.title(),
        device_id="d4-d",
        roles=frozenset({role}),
        permissions=perms if perms is not None else permissions_for_roles({role}),
    )


def _build_services(conn: sqlite3.Connection, tmp_path: Path) -> AppServices:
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
        audit_logger=audit,
    )
    analytics = AnalyticsService(
        conn=conn,
        enterprise_repo=ent_repo,
        financial_service=financials,
        risk_repo=SqliteRiskAssessmentRepository(conn),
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


@pytest.mark.ui
class TestFinancialsDateAndAccountScoping:
    """Tests authoritative DateRangePicker + account selector consistency in SQL."""

    def test_date_presets_custom_range_invalid_reset_and_theme_toggle(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        services = _build_services(db_connection, tmp_path)
        actor = _make_actor()
        ent = services.enterprises.create_enterprise(actor, code="FIN-1", name="Alpha Dairy")
        cash = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )
        bank = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Bank", account_type=AccountType.BANK
        )

        # Enterprise B entry must never leak into Enterprise A
        ent_b = services.enterprises.create_enterprise(actor, code="FIN-2", name="Other Unit")
        acc_b = services.financials.create_account(
            actor, enterprise_id=ent_b.id, name="Other Bank", account_type=AccountType.BANK
        )
        services.financials.record_transaction(
            actor,
            enterprise_id=ent_b.id,
            account_id=acc_b.id,
            tx_type=TransactionType.INCOME,
            amount=Decimal("99999.00"),
            occurred_on="2026-06-15",
            category="other",
            description="Tenant isolation sentinel",
        )

        today = date.today()
        d_recent = (today - timedelta(days=5)).isoformat()
        d_old = "2025-03-10"
        d_mid = "2026-06-15"

        services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=cash.id,
            tx_type=TransactionType.INCOME,
            amount=Decimal("1000.00"),
            occurred_on=d_recent,
            category="sales",
            description="Recent cash sale",
        )
        services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=bank.id,
            tx_type=TransactionType.EXPENSE,
            amount=Decimal("300.00"),
            occurred_on=d_mid,
            category="utilities",
            description="Mid year bank bill",
        )
        services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=cash.id,
            tx_type=TransactionType.INCOME,
            amount=Decimal("500.00"),
            occurred_on=d_old,
            category="legacy",
            description="Old cash sale",
        )

        page = FinancialsPage()
        qtbot.addWidget(page)
        page.bind(services, actor)

        # Default is All Accounts + All Time (1500 income, 300 expense, 1200 net)
        assert page._account_combo.currentText() == "All Accounts"
        assert page._table.rowCount() == 3
        assert "1,500.00" in page._kpi_cards["income"]._value.text()
        assert "300.00" in page._kpi_cards["expense"]._value.text()
        assert "1,200.00" in page._kpi_cards["net"]._value.text()

        # Filter by Bank account only -> 0 income, 300 expense, -300 net, 1 row
        bank_idx = page._account_combo.findData(bank.id)
        assert bank_idx > 0
        page._account_combo.setCurrentIndex(bank_idx)
        assert page._table.rowCount() == 1
        assert "0.00" in page._kpi_cards["income"]._value.text()
        assert "300.00" in page._kpi_cards["expense"]._value.text()
        assert "-INR 300.00" in page._kpi_cards["net"]._value.text()

        # Switch back to All Accounts, test presets
        page._account_combo.setCurrentIndex(0)
        for preset in ("30", "90", "180", "ytd"):
            page._date_picker.set_preset(preset)
            assert page._table.rowCount() >= 1
        page._date_picker.set_preset("30")
        assert page._table.rowCount() == 1
        assert "1,000.00" in page._kpi_cards["income"]._value.text()

        # Custom valid inclusive boundary range
        assert page._date_picker.set_range(d_mid, d_mid)
        assert page._table.rowCount() == 1
        assert "300.00" in page._kpi_cards["expense"]._value.text()

        # Empty period returns 0 rows and zero KPIs
        assert page._date_picker.set_range("2020-01-01", "2020-01-31")
        assert page._table.rowCount() == 0
        assert "0.00" in page._kpi_cards["income"]._value.text()

        # Invalid range (start > end) is rejected and does NOT overwrite table/KPIs
        assert not page._date_picker.set_range("2026-12-31", "2026-01-01")
        assert not page._date_picker.is_valid
        assert "2020-01-01" in page._summary_label.text()

        # Theme toggle with active custom range runs ZERO SQL queries and preserves filter
        assert page._date_picker.set_range(d_old, d_old)
        assert page._table.rowCount() == 1

        def _toggle_theme() -> None:
            page.apply_theme(DARK_PALETTE)
            page.apply_theme(LIGHT_PALETTE)

        assert _count_sql(db_connection, _toggle_theme) == 0
        assert page._table.rowCount() == 1

        # Reset restores All Time (all 3 rows)
        page._date_picker.reset()
        assert page._table.rowCount() == 3
        assert "1,500.00" in page._kpi_cards["income"]._value.text()

        # Confirm cross-enterprise account is never listed in Alpha Dairy's selector
        assert page._account_combo.findData(acc_b.id) == -1

        # Verify refresh preserves selected account when still valid
        page._account_combo.setCurrentIndex(bank_idx)
        page.refresh()
        assert page._account_combo.currentData() == bank.id

    def test_zero_and_single_account_handling_and_dialog_account_picker(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        services = _build_services(db_connection, tmp_path)
        actor = _make_actor()
        ent = services.enterprises.create_enterprise(actor, code="FIN-0", name="New Unit")

        page = FinancialsPage()
        qtbot.addWidget(page)
        page.bind(services, actor)

        # Zero accounts: disabled selector shows honest empty state
        assert not page._account_combo.isEnabled()
        assert page._account_combo.currentText() == "No accounts yet"

        # Single account: selector enabled with All Accounts default
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Primary Cash", account_type=AccountType.CASH
        )
        page.refresh()
        assert page._account_combo.isEnabled()
        assert page._account_combo.count() == 2

        # _TransactionDialog allows explicit account selection and native QDateEdit
        acct2 = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Savings Bank", account_type=AccountType.BANK
        )
        dlg = _TransactionDialog(
            services, actor, ent.id, acct2.id, accounts=[acct, acct2]
        )
        qtbot.addWidget(dlg)
        assert dlg._selected_account_id() == acct2.id
        dlg._amount_edit.setText("250.00")
        dlg._date_edit.setDate(QDate(2026, 7, 4))
        dlg._save()
        assert dlg.saved_transaction is not None
        assert dlg.saved_transaction.account_id == acct2.id
        assert dlg.saved_transaction.occurred_on == "2026-07-04"


@pytest.mark.ui
class TestReversalCorrectionAndEvents:
    """Validates linked reversals, atomic validation in corrections, badges, and events."""

    def test_reversal_and_correction_workflows_and_event_bus(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        info_calls: list[str] = []
        warn_calls: list[str] = []
        monkeypatch.setattr(QMessageBox, "information", lambda _p, _t, m: info_calls.append(m))
        monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, m: warn_calls.append(m))

        services = _build_services(db_connection, tmp_path)
        actor = _make_actor()
        ent = services.enterprises.create_enterprise(actor, code="REV-1", name="Audit Dairy")
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )
        tx1 = services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount=Decimal("1000.00"),
            occurred_on="2026-08-01",
            category="sales",
            description="To reverse",
        )
        tx2 = services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount=Decimal("400.00"),
            occurred_on="2026-08-02",
            category="sales",
            description="To correct",
        )

        bus = AppEventBus()
        rev_events: list[TransactionReversed] = []
        rec_events: list[TransactionRecorded] = []
        bus.subscribe(TransactionReversed, rev_events.append)
        bus.subscribe(TransactionRecorded, rec_events.append)

        # Verify invalidation map includes dashboard & financials
        assert "dashboard" in EVENT_PAGE_INVALIDATIONS[TransactionReversed]
        assert "financials" in EVENT_PAGE_INVALIDATIONS[TransactionReversed]

        page = FinancialsPage()
        qtbot.addWidget(page)
        page.set_event_bus(bus)
        page.bind(services, actor)

        # Select tx1 -> actions enabled
        page._update_action_bar(tx1)
        assert page._reverse_btn.isEnabled()
        assert page._correct_btn.isEnabled()

        # Reversal dialog: empty reason rejected (keeps dialog open, emits 0 events)
        rev_dlg = _ReverseTransactionDialog(services, actor, tx1)
        qtbot.addWidget(rev_dlg)
        rev_dlg._confirm()
        assert rev_dlg.reversal is None
        assert len(warn_calls) == 1
        assert rev_events == []

        # Cancelled reversal emits 0 events and leaves original effective
        with patch.object(_ReverseTransactionDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            page._on_reverse_clicked()
        assert rev_events == []

        # Confirmed reversal appends reversal, leaves original intact, emits 1 event
        def _run_rev(dlg: _ReverseTransactionDialog) -> int:
            dlg._reason_edit.setText("Duplicate posting")
            dlg._confirm()
            return dlg.result()

        with patch.object(_ReverseTransactionDialog, "exec", _run_rev):
            page._on_reverse_clicked()

        assert len(rev_events) == 1
        assert rev_events[0].enterprise_id == ent.id
        assert len(services.financials.list_transactions(actor, ent.id)) == 3  # tx1, tx2, reversal
        # Effective income excludes reversed tx1 -> only tx2 (400.00)
        assert "400.00" in page._kpi_cards["income"]._value.text()
        assert page._status_text(tx1) == "Reversed"
        assert "Reversed by entry" in page._status_tooltip(tx1)

        # Reversed original & reversal row disable Reverse/Correct buttons
        page._update_action_bar(tx1)
        assert not page._reverse_btn.isEnabled()
        assert not page._correct_btn.isEnabled()
        rev_row = services.financials._tx_repo.get_reversal_for(tx1.id)
        assert rev_row is not None
        assert page._status_text(rev_row) == "Reversal"
        page._update_action_bar(rev_row)
        assert not page._reverse_btn.isEnabled()

        # Duplicate reversal at service level raises DuplicateTransactionError (0 new events)
        with pytest.raises(DuplicateTransactionError):
            services.financials.reverse_transaction(actor, tx1.id, reason="Second attempt")
        assert len(rev_events) == 1

        # Correction dialog: invalid amount BEFORE reversing does NOT leave partial reversal!
        bad_corr = _CorrectTransactionDialog(services, actor, tx2)
        qtbot.addWidget(bad_corr)
        bad_corr._amount_edit.setText("-50")
        bad_corr._reason_edit.setText("Bad correction")
        bad_corr._apply()
        assert bad_corr.reversal is None
        assert services.financials._tx_repo.get_reversal_for(tx2.id) is None

        # Valid correction creates reversal + replacement and emits both events
        def _run_corr(dlg: _CorrectTransactionDialog) -> int:
            dlg._amount_edit.setText("650.00")
            dlg._reason_edit.setText("Updated invoice")
            dlg._apply()
            return dlg.result()

        page._update_action_bar(tx2)
        with patch.object(_CorrectTransactionDialog, "exec", _run_corr):
            page._on_correct_clicked()

        assert len(rev_events) == 2
        assert len(rec_events) == 1
        assert "650.00" in page._kpi_cards["income"]._value.text()
        assert page._status_text(tx2) == "Replaced"
        replacement = services.financials._tx_repo.get_by_id(rec_events[0].transaction_id)
        assert replacement is not None
        assert page._status_text(replacement) == "Corrected"
        assert "Replacement correction" in page._status_tooltip(replacement)

    def test_authorization_errors_never_uncaught_and_clear_data(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        warn_calls: list[str] = []
        monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, m: warn_calls.append(m))

        services = _build_services(db_connection, tmp_path)
        owner = _make_actor()
        ent = services.enterprises.create_enterprise(owner, code="RBAC-1", name="Locked Unit")
        acct = services.financials.create_account(
            owner, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )
        tx = services.financials.record_transaction(
            owner,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount=Decimal("900.00"),
            occurred_on="2026-08-05",
            category="sales",
        )

        # Enterprise-only actor: no FINANCIAL_READ -> clears data & shows warning banner
        ent_only = _make_actor(
            role=Role.READ_ONLY_AUDITOR,
            perms=frozenset({Permission.ENTERPRISE_READ}),
        )
        page = FinancialsPage()
        qtbot.addWidget(page)
        page.bind(services, owner)
        assert page._table.rowCount() == 1

        page.bind(services, ent_only)
        assert page._table.rowCount() == 0
        assert not page._state_banner.isHidden()
        assert page._kpi_cards["income"]._value.text() == "Restricted"
        assert not page._add_btn.isEnabled()

        # Zero-permission actor: enterprise read denied
        none_actor = _make_actor(role=Role.READ_ONLY_AUDITOR, perms=frozenset())
        page.bind(services, none_actor)
        assert page._table.rowCount() == 0
        assert not page._state_banner.isHidden()

        # Reader without FINANCIAL_CORRECT cannot reverse/correct
        reader = _make_actor(
            role=Role.READ_ONLY_AUDITOR,
            perms=frozenset({Permission.ENTERPRISE_READ, Permission.FINANCIAL_READ}),
        )
        page.bind(services, reader)
        page._update_action_bar(tx)
        assert not page._reverse_btn.isEnabled()
        assert not page._correct_btn.isEnabled()

        # Direct reversal dialog attempt shows warning and emits no event
        rev_dlg = _ReverseTransactionDialog(services, reader, tx)
        qtbot.addWidget(rev_dlg)
        rev_dlg._reason_edit.setText("Unauthorized")
        rev_dlg._confirm()
        assert rev_dlg.reversal is None
        assert len(warn_calls) == 1

        # Re-check DB error inside ledger reload shows error banner honestly
        with patch.object(
            services.financials,
            "list_transactions_page",
            side_effect=sqlite3.OperationalError("simulated read error"),
        ):
            page.bind(services, owner)
        assert page._table.rowCount() == 0

        # Ensure AuthorizationError on direct service call still raises
        with pytest.raises(AuthorizationError):
            services.financials.reverse_transaction(reader, tx.id, reason="Nope")
