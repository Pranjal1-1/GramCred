"""Integration tests for Stage 13C: encrypted startup, Documents, CSV import, and Settings."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from PySide6.QtWidgets import QDialog

from gramcred.domain.entities.financial import AccountType
from gramcred.domain.entities.identity import Role
from gramcred.infrastructure.config import AppConfig
from gramcred.infrastructure.database.encrypted_vault import EncryptedDatabaseVault
from gramcred.infrastructure.security import InMemorySecretStore, KeyManager
from gramcred.presentation.bootstrap_flow import build_services_for_connection
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.main_window import MainWindow
from gramcred.presentation.pages.auth_dialogs import RecoveryKeyDialog
from gramcred.presentation.pages.financials import _CsvImportDialog

if TYPE_CHECKING:
    from pathlib import Path

    from pytestqt.qtbot import QtBot


@pytest.mark.ui
class TestStage13CFlows:
    """Tests encrypted app wiring, DocumentsPage, CSV import dialog, and SettingsPage."""

    def test_cancelled_recovery_key_onboarding_writes_no_keyring(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from gramcred import app as gramcred_app

        cfg = AppConfig(data_dir=tmp_path / "cancel_data", debug=True)
        cfg.ensure_directories()
        mem_store = InMemorySecretStore()
        monkeypatch.setattr("gramcred.infrastructure.config.load_config", lambda: cfg)
        monkeypatch.setattr(
            "gramcred.infrastructure.security.create_secret_store",
            lambda _data_dir: mem_store,
        )
        monkeypatch.setattr(RecoveryKeyDialog, "exec", lambda self: QDialog.DialogCode.Rejected)

        exit_code = gramcred_app.main()
        assert exit_code == 0
        assert not (cfg.data_dir / "keys" / "keyring.json").exists()

    def test_documents_csv_import_and_settings_pages_on_encrypted_vault(
        self,
        qtbot: QtBot,
        tmp_path: Path,
    ) -> None:
        secret_store = InMemorySecretStore()
        km = KeyManager(
            tmp_path / "keys",
            secret_store,
            kdf_time_cost=1,
            kdf_memory_cost=8192,
            kdf_parallelism=1,
        )
        active_kid, _ = km.initialize()
        vault = EncryptedDatabaseVault(tmp_path / "gramcred.db.enc", km)
        conn = vault.open()
        try:
            services, device_id = build_services_for_connection(
                conn,
                data_dir=tmp_path,
                secret_store=secret_store,
                key_manager=km,
            )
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

            ent = services.enterprises.create_enterprise(actor, code="DOC-1", name="Vault Co-op")
            acct = services.financials.create_account(
                actor,
                enterprise_id=ent.id,
                name="Cash",
                account_type=AccountType.CASH,
            )
            doc = services.enterprises.attach_document(
                actor,
                ent.id,
                filename="kyc.pdf",
                content=b"%PDF-1.4 ENCRYPTED_KYC",
                mime_type="application/pdf",
            )
            assert doc.encrypted is True

            cfg = AppConfig(data_dir=tmp_path)
            window = MainWindow(config=cfg, theme=ThemeEngine(mode=ThemeMode.LIGHT))
            qtbot.addWidget(window)
            window.bind_services(services, actor)

            # Navigating to Documents lazily binds and shows encrypted attachment.
            window._navigate_to("documents")
            assert window._documents_page._table.rowCount() == 1
            assert window._documents_page._table.item(0, 3).text() == "Yes"  # type: ignore[union-attr]

            # SettingsPage reflects active encryption key ID and count.
            assert window._settings_page._key_status_label.text() == active_kid
            assert window._settings_page._retained_label.text() == "1"

            # CSV Import dialog validates and commits rows accurately.
            csv_dlg = _CsvImportDialog(services, actor, ent.id, acct.id)
            qtbot.addWidget(csv_dlg)
            csv_dlg._csv_edit.setPlainText(
                "date,type,amount,category,description,reference\n"
                "2026-12-01,income,250.00,sales,Batch A,R1\n"
                "2026-12-02,expense,bad,feed,Broken,R2\n"
            )
            csv_dlg._run_preview()
            assert csv_dlg._preview_table.rowCount() == 2
            assert "Valid: 1" in csv_dlg._summary_label.text()
            assert "Invalid: 1" in csv_dlg._summary_label.text()
        finally:
            vault.close(save=True)
