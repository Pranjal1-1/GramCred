"""Stage F QA regression tests: theme persistence, fixes, financial accuracy, security, and recovery."""

from __future__ import annotations

import base64
import json
from typing import TYPE_CHECKING

import pytest

from gramcred.domain.entities.financial import (
    AccountType,
    InvalidAmountError,
    TransactionType,
    minor_to_decimal,
    parse_amount_minor,
)
from gramcred.domain.entities.identity import Role
from gramcred.infrastructure.config import (
    load_config,
    load_theme_preference,
    save_theme_preference,
)
from gramcred.infrastructure.database.encrypted_vault import EncryptedDatabaseVault
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.diagnostics import collect_diagnostics
from gramcred.infrastructure.logging import redact_sensitive_fields
from gramcred.infrastructure.security import (
    AesGcmEncryptor,
    EncryptionError,
    InMemorySecretStore,
    KeyManager,
    decrypt_container_bytes,
    encrypt_container_bytes,
)
from gramcred.presentation.bootstrap_flow import build_services_for_connection
from gramcred.presentation.design_system.formatters import format_evidence_text
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.main_window import MainWindow

if TYPE_CHECKING:
    from pathlib import Path

    from pytestqt.qtbot import QtBot


class TestStageFMinorFixes:
    """Regression tests for Stage F minor fixes."""

    def test_theme_preference_persists_across_config_reloads(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            "gramcred.infrastructure.config._default_data_dir",
            lambda: tmp_path,
        )
        assert load_theme_preference(tmp_path) is None
        save_theme_preference(tmp_path, "dark")
        assert load_theme_preference(tmp_path) == "dark"
        cfg = load_config()
        assert cfg.ui.theme == "dark"

        save_theme_preference(tmp_path, "light")
        assert load_config().ui.theme == "light"

        # Invalid value rejected without corrupting saved preference.
        with pytest.raises(ValueError, match="Invalid theme"):
            save_theme_preference(tmp_path, "neon")
        assert load_theme_preference(tmp_path) == "light"

        # Corrupt JSON fails safely to None.
        (tmp_path / "preferences.json").write_text("{corrupt", encoding="utf-8")
        assert load_theme_preference(tmp_path) is None

    def test_format_evidence_text_removes_redundant_currency_suffix(self) -> None:
        assert (
            format_evidence_text("Recorded expense of 1920000 minor (INR)")
            == "Recorded expense of INR 19,200.00"
        )
        assert (
            format_evidence_text("Recorded income of 500000 minor (USD)")
            == "Recorded income of USD 5,000.00"
        )
        assert (
            format_evidence_text("Net cash flow is -650000 minor across 3 period(s)")
            == "Net cash flow is -INR 6,500.00 across 3 period(s)"
        )

    @pytest.mark.ui
    def test_documents_sha256_grouped_4x16_and_settings_saves_theme(
        self,
        qtbot: QtBot,
        tmp_path: Path,
    ) -> None:
        store = InMemorySecretStore()
        km = KeyManager(tmp_path / "keys", store, kdf_time_cost=1, kdf_memory_cost=8192, kdf_parallelism=1)
        km.initialize()
        vault = EncryptedDatabaseVault(tmp_path / "gramcred.db.enc", km)
        conn = vault.open()
        try:
            initialize_schema(conn)
            services, dev_id = build_services_for_connection(
                conn, data_dir=tmp_path, secret_store=store, key_manager=km
            )
            services.auth.create_user(
                username="qa",
                display_name="QA Owner",
                password="StrongQaPassword1!",
                roles=frozenset({Role.OWNER}),
            )
            actor = services.auth.authenticate(
                username="qa", password="StrongQaPassword1!", device_id=dev_id
            ).context
            ent = services.enterprises.create_enterprise(actor, code="QA-1", name="QA Co")
            doc = services.enterprises.attach_document(
                actor, ent.id, filename="hash_test.pdf", content=b"%PDF-1.4 TEST"
            )

            from gramcred.infrastructure.config import AppConfig

            cfg = AppConfig(data_dir=tmp_path)
            window = MainWindow(config=cfg, theme=ThemeEngine(mode=ThemeMode.LIGHT))
            qtbot.addWidget(window)
            window.bind_services(services, actor)
            window._navigate_to("documents")
            window._documents_page._table.selectRow(0)

            lines = window._documents_page._d_sha.text().splitlines()
            assert len(lines) == 4
            assert all(len(line) == 16 for line in lines)
            assert "".join(lines) == doc.sha256
            assert window._documents_page._d_sha.toolTip() == doc.sha256

            # Settings theme switch persists preferences.json inside data_dir.
            window._settings_page._theme_combo.setCurrentIndex(
                window._settings_page._theme_combo.findData("dark")
            )
            assert load_theme_preference(tmp_path) == "dark"
        finally:
            vault.close(save=True)


class TestStageFFinancialSecurityRecovery:
    """End-to-end Stage F financial precision, security, and recovery checks."""

    def test_financial_decimal_boundaries_and_reversals(self, tmp_path: Path) -> None:
        # Exact integer minor-unit boundaries (no binary float drift).
        assert parse_amount_minor("0.10") + parse_amount_minor("0.20") == parse_amount_minor("0.30")
        assert parse_amount_minor("999999999.99") == 99_999_999_999
        assert str(minor_to_decimal(-1)) == "-0.01"
        with pytest.raises(InvalidAmountError):
            parse_amount_minor("-10.00", allow_negative=False)

    def test_aes_gcm_nonce_uniqueness_and_container_tamper_resistance(self, tmp_path: Path) -> None:
        store = InMemorySecretStore()
        km = KeyManager(tmp_path / "keys", store, kdf_time_cost=1, kdf_memory_cost=8192, kdf_parallelism=1)
        km.initialize()
        enc = AesGcmEncryptor.from_secret_store(store)

        nonces: set[str] = set()
        for _ in range(60):
            env = json.loads(enc.encrypt_bytes(b"same-plaintext", aad=b"evt-1"))
            nonce_b64 = str(env["nonce"])
            assert len(base64.b64decode(nonce_b64)) == 12
            nonces.add(nonce_b64)
        assert len(nonces) == 60

        # Container purpose mismatch & truncation must fail authentication.
        container = encrypt_container_bytes(b"database-bytes" * 100, key_manager=km, purpose="db")
        with pytest.raises(EncryptionError):
            decrypt_container_bytes(container, key_manager=km, expected_purpose="backup")
        with pytest.raises(EncryptionError):
            decrypt_container_bytes(container[:-8], key_manager=km, expected_purpose="db")

    def test_log_redaction_strips_secrets_and_financial_fields(self) -> None:
        event = {
            "event": "test.event",
            "password": "secret-value",
            "recovery_key": "ABCD-EFGH",
            "root_key": b"raw-bytes",
            "amount_minor": 12345,
            "nested": {"balance": 999, "safe_id": "abc"},
        }
        cleaned = redact_sensitive_fields(None, "info", event)
        assert cleaned["password"] == "[REDACTED]"
        assert cleaned["recovery_key"] == "[REDACTED]"
        assert cleaned["root_key"] == "[REDACTED]"
        assert cleaned["amount_minor"] == "[REDACTED]"
        assert cleaned["nested"] == {"balance": "[REDACTED]", "safe_id": "abc"}

    def test_isolated_backup_restore_and_dpapi_loss_recovery(self, tmp_path: Path) -> None:
        live_dir = tmp_path / "live"
        live_store = InMemorySecretStore()
        km = KeyManager(
            live_dir / "keys", live_store, kdf_time_cost=1, kdf_memory_cost=8192, kdf_parallelism=1
        )
        _, recovery_key = km.initialize()
        vault = EncryptedDatabaseVault(live_dir / "gramcred.db.enc", km)
        conn = vault.open()
        services, dev_id = build_services_for_connection(
            conn, data_dir=live_dir, secret_store=live_store, key_manager=km
        )
        services.auth.create_user(
            username="owner",
            display_name="Owner",
            password="StrongPassword123!",
            roles=frozenset({Role.OWNER}),
        )
        actor = services.auth.authenticate(
            username="owner", password="StrongPassword123!", device_id=dev_id
        ).context
        ent = services.enterprises.create_enterprise(actor, code="REC-1", name="Recovery Dairy")
        acct = services.financials.create_account(
            actor, enterprise_id=ent.id, name="Main", account_type=AccountType.CASH
        )
        services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount="12345.67",
            occurred_on="2026-12-01",
            category="milk",
        )
        doc = services.enterprises.attach_document(
            actor, ent.id, filename="kyc.pdf", content=b"%PDF-1.4 SECRET_KYC"
        )
        backup = services.backups.create_backup(note="Stage F recovery test")
        assert backup.encrypted is True
        assert backup.verified is True

        # Add a post-backup mutation that must disappear after restoring the earlier snapshot.
        services.financials.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.EXPENSE,
            amount="500.00",
            occurred_on="2026-12-05",
            category="feed",
        )
        assert services.financials.get_summary(actor, ent.id).net_cash_flow_minor == 1_184_567

        # Restore into the database and verify original pre-expense state returns accurately.
        report = services.backups.restore_backup(backup.id)
        assert report.checksum_verified is True
        assert report.integrity_ok is True
        assert services.financials.get_summary(actor, ent.id).net_cash_flow_minor == 1_234_567
        assert services.enterprises.read_document(actor, doc.id)[1] == b"%PDF-1.4 SECRET_KYC"

        # Diagnostics must never expose enterprise name, recovery key, or password.
        diag_text = json.dumps(collect_diagnostics(conn))
        assert "Recovery Dairy" not in diag_text
        assert recovery_key not in diag_text
        assert "StrongPassword123!" not in diag_text
        vault.close(save=True)

        # Simulate total OS secret-store (DPAPI) loss and recover strictly via Recovery Key.
        empty_store = InMemorySecretStore()
        recovered_km = KeyManager(
            live_dir / "keys", empty_store, kdf_time_cost=1, kdf_memory_cost=8192, kdf_parallelism=1
        )
        with pytest.raises(RuntimeError, match="recovery key"):
            recovered_km.get_root_key()

        assert recovered_km.rewrap_dpapi_with_recovery_key(recovery_key) == 1
        reopened = EncryptedDatabaseVault(live_dir / "gramcred.db.enc", recovered_km)
        reopened_conn = reopened.open()
        try:
            res_services, _ = build_services_for_connection(
                reopened_conn, data_dir=live_dir, secret_store=empty_store, key_manager=recovered_km
            )
            assert res_services.financials.get_summary(actor, ent.id).net_cash_flow_minor == 1_234_567

            # Corrupt backup detection: flip a byte in the backup ciphertext.
            from pathlib import Path as _Path

            bkp_path = _Path(backup.file_path)
            raw = bytearray(bkp_path.read_bytes())
            raw[-1] ^= 0xFF
            bkp_path.write_bytes(bytes(raw))
            assert not res_services.backups.verify_backup(backup.id)
        finally:
            reopened.close(save=False)
