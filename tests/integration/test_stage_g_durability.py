"""Stage G crash-safe persistence and data durability tests."""

from __future__ import annotations

import errno
import threading
from typing import TYPE_CHECKING

import pytest
from PySide6.QtWidgets import QMessageBox

from gramcred.domain.entities.ai import AiContextScope
from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import Role
from gramcred.infrastructure.config import AppConfig
from gramcred.infrastructure.database.encrypted_vault import (
    EncryptedDatabaseVault,
    VaultPersistenceError,
)
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.security import InMemorySecretStore, KeyManager
from gramcred.presentation.bootstrap_flow import build_services_for_connection
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.main_window import MainWindow

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


def _make_km(tmp_path: Path) -> tuple[KeyManager, InMemorySecretStore]:
    store = InMemorySecretStore()
    km = KeyManager(
        tmp_path / "keys",
        store,
        kdf_time_cost=1,
        kdf_memory_cost=8192,
        kdf_parallelism=1,
    )
    km.initialize()
    return km, store


def _bootstrap_services(
    vault: EncryptedDatabaseVault,
    data_dir: Path,
    store: InMemorySecretStore,
    km: KeyManager,
) -> tuple[sqlite3.Connection, AppServices, AuthenticatedContext]:
    conn = vault.open()
    initialize_schema(conn)
    services, dev_id = build_services_for_connection(
        conn, data_dir=data_dir, secret_store=store, key_manager=km
    )
    services.auth.create_user(
        username="owner",
        display_name="Owner",
        password="StrongOwnerPassword1!",
        roles=frozenset({Role.OWNER}),
    )
    actor = services.auth.authenticate(
        username="owner", password="StrongOwnerPassword1!", device_id=dev_id
    ).context
    return conn, services, actor


@pytest.mark.integration
class TestStageGCrashSafePersistence:
    """Verifies automatic post-commit encrypted checkpoints and failure handling."""

    def test_committed_mutations_survive_abnormal_termination_without_shutdown_save(
        self,
        tmp_path: Path,
    ) -> None:
        """Simulates process crash (close(save=False)) after financial/ent/doc/AI commits."""
        km, store = _make_km(tmp_path)
        db_enc = tmp_path / "gramcred.db.enc"
        vault = EncryptedDatabaseVault(db_enc, km)
        _, services, actor = _bootstrap_services(vault, tmp_path, store, km)

        ent = services.enterprises.create_enterprise(actor, code="DUR-1", name="Durable Dairy")
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )
        services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount="9876.54",
            occurred_on="2026-12-20",
            category="milk",
        )
        doc = services.enterprises.attach_document(
            actor, ent.id, filename="receipt.pdf", content=b"%PDF-1.4 DURABLE"
        )
        conv, _, _ = services.ai.send_message(
            actor,
            "Summarize financials",
            enterprise_id=ent.id,
            context_scope=AiContextScope.FINANCIAL_SUMMARY,
        )
        assert vault.is_dirty is False
        assert vault.save_count >= 5

        # Simulate abrupt crash: NO save on close!
        vault.close(save=False)

        # Reopen fresh vault and confirm every committed domain record survived.
        reopened = EncryptedDatabaseVault(db_enc, km)
        conn2 = reopened.open()
        try:
            s2, _ = build_services_for_connection(
                conn2, data_dir=tmp_path, secret_store=store, key_manager=km
            )
            assert s2.enterprises.get_enterprise(actor, ent.id).name == "Durable Dairy"
            assert s2.financials.get_summary(actor, ent.id).net_cash_flow_minor == 987_654
            assert s2.enterprises.read_document(actor, doc.id)[1] == b"%PDF-1.4 DURABLE"
            assert len(s2.ai.get_messages(actor, conv.id, enterprise_id=ent.id)) == 2
        finally:
            reopened.close(save=False)

    def test_batch_checkpoint_coalesces_rapid_mutations_into_single_save(
        self,
        tmp_path: Path,
    ) -> None:
        km, store = _make_km(tmp_path)
        db_enc = tmp_path / "gramcred.db.enc"
        vault = EncryptedDatabaseVault(db_enc, km)
        _, services, actor = _bootstrap_services(vault, tmp_path, store, km)
        ent = services.enterprises.create_enterprise(actor, code="BAT-1", name="Batch Co")
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )

        saves_before = vault.save_count
        with vault.batch_checkpoint():
            for i in range(15):
                services.financials.record_transaction(
                    actor,
                    enterprise_id=ent.id,
                    account_id=acct.id,
                    tx_type=TransactionType.INCOME,
                    amount="100.00",
                    occurred_on="2026-12-01",
                    description=f"Batch row {i}",
                )
        # Exactly one coalesced save after 15 tx + 15 audit commits.
        assert vault.save_count == saves_before + 1
        assert vault.is_dirty is False

        # Survives abnormal close without save.
        vault.close(save=False)
        reopened = EncryptedDatabaseVault(db_enc, km)
        conn2 = reopened.open()
        try:
            s2, _ = build_services_for_connection(
                conn2, data_dir=tmp_path, secret_store=store, key_manager=km
            )
            assert s2.financials.get_summary(actor, ent.id).net_cash_flow_minor == 150_000
        finally:
            reopened.close(save=False)

    def test_shutdown_flush_persists_pending_dirty_state(self, tmp_path: Path) -> None:
        km, store = _make_km(tmp_path)
        db_enc = tmp_path / "gramcred.db.enc"
        vault = EncryptedDatabaseVault(db_enc, km, auto_checkpoint=False)
        _, services, actor = _bootstrap_services(vault, tmp_path, store, km)
        ent = services.enterprises.create_enterprise(actor, code="FL-1", name="Flush Co")
        assert vault.is_dirty is True

        # Clean close flushes pending dirty mutations durably.
        vault.close(save=True)
        reopened = EncryptedDatabaseVault(db_enc, km)
        conn2 = reopened.open()
        try:
            s2, _ = build_services_for_connection(
                conn2, data_dir=tmp_path, secret_store=store, key_manager=km
            )
            assert s2.enterprises.get_enterprise(actor, ent.id).name == "Flush Co"
        finally:
            reopened.close(save=False)

    @pytest.mark.parametrize(
        "exc_factory",
        [
            lambda: OSError(errno.ENOSPC, "No space left on device"),
            lambda: PermissionError("Access denied"),
        ],
    )
    def test_disk_full_and_permission_errors_preserve_prior_valid_container(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        exc_factory: Callable[[], OSError],
    ) -> None:
        km, store = _make_km(tmp_path)
        db_enc = tmp_path / "gramcred.db.enc"
        statuses: list[tuple[bool, str]] = []
        vault = EncryptedDatabaseVault(
            db_enc, km, on_save_status=lambda ok, msg: statuses.append((ok, msg))
        )
        _, services, actor = _bootstrap_services(vault, tmp_path, store, km)
        ent = services.enterprises.create_enterprise(actor, code="OK-1", name="Safe Prior State")
        prior_bytes = db_enc.read_bytes()

        # Fail atomic write (simulating ENOSPC / PermissionError).
        monkeypatch.setattr(
            "gramcred.infrastructure.database.encrypted_vault.write_container_file_atomic",
            lambda _path, _data: (_ for _ in ()).throw(exc_factory()),
        )
        with pytest.raises(VaultPersistenceError):
            services.enterprises.create_enterprise(actor, code="FAIL-1", name="Unsaved Row")

        assert vault.is_dirty is True
        assert vault.last_save_error is not None
        assert statuses[-1][0] is False
        # Existing encrypted database file on disk must remain byte-for-byte untouched!
        assert db_enc.read_bytes() == prior_bytes

        # Reopening after crash reads the last valid persisted state cleanly.
        vault.close(save=False)
        reopened = EncryptedDatabaseVault(db_enc, km)
        conn2 = reopened.open()
        try:
            s2, _ = build_services_for_connection(
                conn2, data_dir=tmp_path, secret_store=store, key_manager=km
            )
            ents = s2.enterprises.list_enterprises(actor)
            assert [e.id for e in ents] == [ent.id]
        finally:
            reopened.close(save=False)

    def test_stale_temp_file_cleaned_on_reopen_and_recovery_retry_succeeds(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        km, store = _make_km(tmp_path)
        db_enc = tmp_path / "gramcred.db.enc"
        vault = EncryptedDatabaseVault(db_enc, km)
        _, services, actor = _bootstrap_services(vault, tmp_path, store, km)
        ent = services.enterprises.create_enterprise(actor, code="TMP-1", name="Stale Temp Co")

        # Simulate interrupted replacement leaving an orphaned temp file beside gramcred.db.enc.
        stale_tmp = tmp_path / "gramcred.db.enc.interrupted.tmp"
        stale_tmp.write_bytes(b"PARTIAL_GARBAGE")
        vault.close(save=False)

        reopened = EncryptedDatabaseVault(db_enc, km)
        conn2 = reopened.open()
        try:
            assert not stale_tmp.exists()
            s2, _ = build_services_for_connection(
                conn2, data_dir=tmp_path, secret_store=store, key_manager=km
            )
            assert s2.enterprises.get_enterprise(actor, ent.id).name == "Stale Temp Co"

            # Simulate transient failure then successful retry via flush().
            real_writer = __import__(
                "gramcred.infrastructure.security.aead_container",
                fromlist=["write_container_file_atomic"],
            ).write_container_file_atomic
            fail_once = {"flag": True}

            def _flaky_write(path: Path, data: bytes) -> None:
                if fail_once["flag"]:
                    fail_once["flag"] = False
                    raise OSError(errno.ENOSPC, "Disk full")
                real_writer(path, data)

            monkeypatch.setattr(
                "gramcred.infrastructure.database.encrypted_vault.write_container_file_atomic",
                _flaky_write,
            )
            with pytest.raises(VaultPersistenceError):
                s2.enterprises.create_enterprise(actor, code="RETRY-1", name="Recovered Retry Co")
            assert reopened.is_dirty is True
            assert reopened.flush() is True
            assert reopened.is_dirty is False
        finally:
            reopened.close(save=False)

        verify_vault = EncryptedDatabaseVault(db_enc, km)
        conn3 = verify_vault.open()
        try:
            s3, _ = build_services_for_connection(
                conn3, data_dir=tmp_path, secret_store=store, key_manager=km
            )
            codes = {e.code for e in s3.enterprises.list_enterprises(actor)}
            assert {"TMP-1", "RETRY-1"}.issubset(codes)
        finally:
            verify_vault.close(save=False)

    def test_backup_restore_after_checkpoints_persists_without_shutdown_save(
        self,
        tmp_path: Path,
    ) -> None:
        km, store = _make_km(tmp_path)
        db_enc = tmp_path / "gramcred.db.enc"
        vault = EncryptedDatabaseVault(db_enc, km)
        _, services, actor = _bootstrap_services(vault, tmp_path, store, km)
        ent = services.enterprises.create_enterprise(actor, code="BR-1", name="Checkpoint Co")
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )
        services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount="2500.00",
            occurred_on="2026-12-01",
        )
        backup = services.backups.create_backup(note="Checkpoint snapshot")
        services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.EXPENSE,
            amount="400.00",
            occurred_on="2026-12-02",
        )
        services.backups.restore_backup(backup.id)
        vault.close(save=False)

        reopened = EncryptedDatabaseVault(db_enc, km)
        conn2 = reopened.open()
        try:
            s2, _ = build_services_for_connection(
                conn2, data_dir=tmp_path, secret_store=store, key_manager=km
            )
            assert s2.financials.get_summary(actor, ent.id).net_cash_flow_minor == 250_000
        finally:
            reopened.close(save=False)

    def test_concurrent_mutations_and_explicit_saves_stay_consistent(
        self,
        tmp_path: Path,
    ) -> None:
        km, store = _make_km(tmp_path)
        db_enc = tmp_path / "gramcred.db.enc"
        vault = EncryptedDatabaseVault(db_enc, km)
        _, services, actor = _bootstrap_services(vault, tmp_path, store, km)
        ent = services.enterprises.create_enterprise(actor, code="CON-1", name="Concurrent Co")
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH
        )
        errors: list[Exception] = []

        def _saver() -> None:
            for _ in range(10):
                try:
                    vault.save()
                except Exception as exc:  # pragma: no cover - asserted empty
                    errors.append(exc)

        t = threading.Thread(target=_saver)
        t.start()
        for i in range(10):
            services.financials.record_transaction(
                actor,
                enterprise_id=ent.id,
                account_id=acct.id,
                tx_type=TransactionType.INCOME,
                amount="50.00",
                occurred_on="2026-12-03",
                description=f"Concurrent {i}",
            )
        t.join(timeout=10)
        assert not errors
        vault.close(save=False)

        reopened = EncryptedDatabaseVault(db_enc, km)
        conn2 = reopened.open()
        try:
            s2, _ = build_services_for_connection(
                conn2, data_dir=tmp_path, secret_store=store, key_manager=km
            )
            assert s2.financials.get_summary(actor, ent.id).net_cash_flow_minor == 50_000
        finally:
            reopened.close(save=False)

    @pytest.mark.ui
    def test_main_window_close_warns_and_stays_open_on_flush_failure(
        self,
        qtbot: QtBot,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        window = MainWindow(config=AppConfig(data_dir=tmp_path), theme=ThemeEngine(mode=ThemeMode.LIGHT))
        qtbot.addWidget(window)
        window.show()

        def _failing_flush() -> bool:
            raise VaultPersistenceError("Simulated disk full on exit")

        window.set_vault_flush_callback(_failing_flush)
        monkeypatch.setattr(
            QMessageBox, "warning", lambda *a, **kw: QMessageBox.StandardButton.Yes
        )
        window.close()
        assert window.isVisible()

        # User explicitly elects to close anyway (No -> don't stay open).
        monkeypatch.setattr(
            QMessageBox, "warning", lambda *a, **kw: QMessageBox.StandardButton.No
        )
        window.close()
        assert not window.isVisible()
