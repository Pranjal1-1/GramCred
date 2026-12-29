"""Integration tests for Record Transaction dialog Save Entry button and persistence."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QDialog, QMessageBox, QPushButton

from gramcred.domain.entities.financial import TransactionType
from gramcred.domain.entities.identity import Role
from gramcred.infrastructure.database.encrypted_vault import EncryptedDatabaseVault
from gramcred.infrastructure.security import InMemorySecretStore, KeyManager
from gramcred.presentation.bootstrap_flow import build_services_for_connection
from gramcred.presentation.pages.financials import FinancialsPage, _TransactionDialog

if TYPE_CHECKING:
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


def _find_button(widget: QDialog, text: str) -> QPushButton:
    for btn in widget.findChildren(QPushButton):
        if btn.text() == text:
            return btn
    raise AssertionError(f"Button {text!r} not found")


def _open_encrypted_env(
    tmp_path: Path,
    secret_store: InMemorySecretStore | None = None,
) -> tuple[EncryptedDatabaseVault, KeyManager, InMemorySecretStore, AppServices, str]:
    store = secret_store or InMemorySecretStore()
    km = KeyManager(
        tmp_path / "keys",
        store,
        kdf_time_cost=1,
        kdf_memory_cost=8192,
        kdf_parallelism=1,
    )
    if not km.is_initialized:
        km.initialize()
    vault = EncryptedDatabaseVault(tmp_path / "gramcred.db.enc", km)
    conn = vault.open()
    services, device_id = build_services_for_connection(
        conn,
        data_dir=tmp_path,
        secret_store=store,
        key_manager=km,
    )
    return vault, km, store, services, device_id


def _bootstrap_actor(
    services: AppServices,
    device_id: str,
) -> tuple[AuthenticatedContext, str]:
    services.auth.create_user(
        username="owner",
        display_name="Owner",
        password="StrongOwnerPassword!",
        roles=frozenset({Role.OWNER}),
    )
    actor = services.auth.authenticate(
        username="owner",
        password="StrongOwnerPassword!",
        device_id=device_id,
    ).context
    ent = services.enterprises.create_enterprise(actor, code="FIN-UI", name="Ledger Dairy")
    return actor, ent.id


@pytest.mark.ui
class TestRecordTransactionSaveEntry:
    """Clicks Save Entry and verifies persistence, totals, validation, DB errors, and reload."""

    def test_income_and_expense_save_refresh_totals_and_persist_encrypted(
        self,
        qtbot: QtBot,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        info_calls: list[tuple[str, str]] = []
        warn_calls: list[tuple[str, str]] = []
        crit_calls: list[tuple[str, str]] = []

        monkeypatch.setattr(
            QMessageBox,
            "information",
            lambda _parent, title, text: info_calls.append((title, text)),
        )
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            lambda _parent, title, text: warn_calls.append((title, text)),
        )
        monkeypatch.setattr(
            QMessageBox,
            "critical",
            lambda _parent, title, text: crit_calls.append((title, text)),
        )

        vault, _km, store, services, device_id = _open_encrypted_env(tmp_path)
        actor, ent_id = _bootstrap_actor(services, device_id)

        page = FinancialsPage()
        qtbot.addWidget(page)
        page.bind(services, actor)

        # Open dialog via FinancialsPage helper, mock exec() to click Save Entry button.
        def _click_save_income(dlg: _TransactionDialog) -> int:
            dlg._type_combo.setCurrentIndex(0)  # Income
            dlg._amount_edit.setText("1250.50")
            dlg._date_edit.setDate(QDate.fromString("2026-12-10", Qt.DateFormat.ISODate))
            dlg._category_edit.setText("milk_sales")
            dlg._desc_edit.setText("Morning Dairy Batch")
            dlg.show()
            qtbot.mouseClick(_find_button(dlg, "Save Entry"), Qt.MouseButton.LeftButton)
            return dlg.result()

        monkeypatch.setattr(_TransactionDialog, "exec", _click_save_income)
        page._open_tx_dialog()

        assert warn_calls == []
        assert crit_calls == []
        assert len(info_calls) == 1
        assert "1,250.50" in info_calls[0][1]
        assert page._table.rowCount() == 1
        assert "Income: INR 1,250.50" in page._summary_label.text()
        assert "Expense: INR 0.00" in page._summary_label.text()
        assert "Net: INR 1,250.50" in page._summary_label.text()

        # Save an Expense entry by clicking Save Entry.
        def _click_save_expense(dlg: _TransactionDialog) -> int:
            dlg._type_combo.setCurrentIndex(1)  # Expense
            dlg._amount_edit.setText("250.25")
            dlg._date_edit.setDate(QDate.fromString("2026-12-11", Qt.DateFormat.ISODate))
            dlg._category_edit.setText("feed")
            dlg._desc_edit.setText("Cattle Feed Bag")
            dlg.show()
            qtbot.mouseClick(_find_button(dlg, "Save Entry"), Qt.MouseButton.LeftButton)
            return dlg.result()

        monkeypatch.setattr(_TransactionDialog, "exec", _click_save_expense)
        page._open_tx_dialog()

        assert warn_calls == []
        assert crit_calls == []
        assert len(info_calls) == 2
        assert page._table.rowCount() == 2
        assert "Income: INR 1,250.50" in page._summary_label.text()
        assert "Expense: INR 250.25" in page._summary_label.text()
        assert "Net: INR 1,000.25" in page._summary_label.text()

        # Persist, close, and verify ciphertext contains zero plaintext strings.
        vault.close(save=True)
        raw_enc = (tmp_path / "gramcred.db.enc").read_bytes()
        assert b"Morning Dairy Batch" not in raw_enc
        assert b"Cattle Feed Bag" not in raw_enc

        # Reopen encrypted database from disk and confirm persistence.
        vault2, _km2, _store2, services2, device_id2 = _open_encrypted_env(tmp_path, store)
        try:
            actor2 = services2.auth.authenticate(
                username="owner",
                password="StrongOwnerPassword!",
                device_id=device_id2,
            ).context
            persisted = services2.financials.list_transactions(actor2, ent_id)
            assert len(persisted) == 2
            types_and_amounts = {(t.tx_type, t.amount_minor) for t in persisted}
            assert types_and_amounts == {
                (TransactionType.INCOME, 125050),
                (TransactionType.EXPENSE, 25025),
            }
        finally:
            vault2.close(save=False)

    @pytest.mark.parametrize(
        ("amount", "date_str"),
        [
            ("", "2026-12-10"),
            ("-50.00", "2026-12-10"),
            ("not_a_number", "2026-12-10"),
            ("0", "2026-12-10"),
        ],
    )
    def test_invalid_inputs_keep_dialog_open_show_error_and_preserve_values(
        self,
        qtbot: QtBot,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        amount: str,
        date_str: str,
    ) -> None:
        warn_calls: list[tuple[str, str]] = []
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            lambda _parent, title, text: warn_calls.append((title, text)),
        )

        vault, _km, _store, services, device_id = _open_encrypted_env(tmp_path)
        try:
            from gramcred.domain.entities.financial import AccountType

            actor, ent_id = _bootstrap_actor(services, device_id)
            acct = services.financials.create_account(
                actor,
                enterprise_id=ent_id,
                name="Primary Cash",
                account_type=AccountType.CASH,
            )
            dlg = _TransactionDialog(services, actor, ent_id, acct.id)
            qtbot.addWidget(dlg)
            dlg._amount_edit.setText(amount)
            dlg._date_edit.setDate(QDate.fromString(date_str, Qt.DateFormat.ISODate))
            dlg._category_edit.setText("keep_cat")
            dlg._desc_edit.setText("keep_desc")
            dlg.show()

            qtbot.mouseClick(_find_button(dlg, "Save Entry"), Qt.MouseButton.LeftButton)

            assert dlg.result() == 0
            assert dlg.isVisible()
            assert dlg.saved_transaction is None
            assert len(warn_calls) == 1
            assert dlg._amount_edit.text() == amount
            assert dlg._date_edit.date().toString(Qt.DateFormat.ISODate) == date_str
            assert dlg._category_edit.text() == "keep_cat"
            assert dlg._desc_edit.text() == "keep_desc"
            assert services.financials.list_transactions(actor, ent_id) == []
        finally:
            vault.close(save=False)

    def test_database_error_keeps_dialog_open_and_preserves_values(
        self,
        qtbot: QtBot,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        crit_calls: list[tuple[str, str]] = []
        monkeypatch.setattr(
            QMessageBox,
            "critical",
            lambda _parent, title, text: crit_calls.append((title, text)),
        )

        vault, _km, _store, services, device_id = _open_encrypted_env(tmp_path)
        try:
            from gramcred.domain.entities.financial import AccountType

            actor, ent_id = _bootstrap_actor(services, device_id)
            acct = services.financials.create_account(
                actor,
                enterprise_id=ent_id,
                name="Primary Cash",
                account_type=AccountType.CASH,
            )

            def _raise_db_err(*_args: object, **_kwargs: object) -> None:
                raise sqlite3.OperationalError("simulated disk I/O error")

            monkeypatch.setattr(services.financials._tx_repo, "append", _raise_db_err)

            dlg = _TransactionDialog(services, actor, ent_id, acct.id)
            qtbot.addWidget(dlg)
            dlg._amount_edit.setText("500.00")
            dlg._date_edit.setDate(QDate.fromString("2026-12-10", Qt.DateFormat.ISODate))
            dlg._category_edit.setText("sales")
            dlg._desc_edit.setText("Preserved Note")
            dlg.show()

            qtbot.mouseClick(_find_button(dlg, "Save Entry"), Qt.MouseButton.LeftButton)

            assert dlg.result() == 0
            assert dlg.isVisible()
            assert dlg.saved_transaction is None
            assert len(crit_calls) == 1
            assert "database error" in crit_calls[0][1].lower()
            assert dlg._amount_edit.text() == "500.00"
            assert dlg._desc_edit.text() == "Preserved Note"
        finally:
            vault.close(save=False)
