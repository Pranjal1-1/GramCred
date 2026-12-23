"""Integration tests for encrypted DB vault, migration, recovery, backups, and doc vault."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from gramcred.application.auth_service import AuthService
from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.financial_service import FinancialService
from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import Role
from gramcred.infrastructure.backup import BackupVerificationError, EncryptedBackupService
from gramcred.infrastructure.database.encrypted_vault import (
    DatabaseMigrationError,
    EncryptedDatabaseVault,
    migrate_plaintext_database,
    recover_interrupted_migration,
)
from gramcred.infrastructure.database.engine import (
    close_engine,
    create_engine,
    get_schema_version,
    initialize_schema,
)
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
from gramcred.infrastructure.database.identity_repositories import (
    SqliteDeviceRepository,
    SqliteLoginAttemptTracker,
    SqliteSessionRepository,
    SqliteUserRepository,
)
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.security import (
    Argon2PasswordHasher,
    DeviceIdentityManager,
    EncryptionError,
    InMemorySecretStore,
    KeyManager,
)
from gramcred.infrastructure.storage import (
    EncryptedDocumentBlobStore,
    LocalDocumentBlobStore,
)

if TYPE_CHECKING:
    import sqlite3


def _build_km(tmp_path: Path, store: InMemorySecretStore | None = None) -> tuple[KeyManager, str]:
    secret_store = store or InMemorySecretStore()
    km = KeyManager(
        tmp_path / "keys",
        secret_store,
        kdf_time_cost=1,
        kdf_memory_cost=8192,
        kdf_parallelism=1,
    )
    _, recovery_key = km.initialize()
    return km, recovery_key


def _seed_plaintext_db(db_path: Path, tmp_path: Path) -> tuple[str, str, str]:
    conn = create_engine(db_path)
    try:
        initialize_schema(conn)
        audit = SqliteAuditLogger(conn)
        secret_store = InMemorySecretStore()
        device_repo = SqliteDeviceRepository(conn)
        device = DeviceIdentityManager(device_repo, secret_store).ensure_device("Seed PC")
        auth = AuthService(
            user_repo=SqliteUserRepository(conn),
            device_repo=device_repo,
            session_repo=SqliteSessionRepository(conn),
            attempt_tracker=SqliteLoginAttemptTracker(conn),
            password_hasher=Argon2PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1),
            audit_logger=audit,
        )
        user = auth.create_user(
            username="owner",
            display_name="Owner",
            password="InitialPassword123!",
            roles=frozenset({Role.OWNER}),
        )
        actor = auth.authenticate(
            username="owner",
            password="InitialPassword123!",
            device_id=device.id,
        ).context
        ent = EnterpriseService(
            enterprise_repo=SqliteEnterpriseRepository(conn),
            assignment_repo=SqliteAssignmentRepository(conn),
            document_repo=SqliteDocumentRepository(conn),
            blob_store=LocalDocumentBlobStore(tmp_path / "legacy_docs"),
            audit_logger=audit,
        ).create_enterprise(actor, code="MIG-1", name="Secret Rural Enterprise")

        fin = FinancialService(
            account_repo=SqliteFinancialAccountRepository(conn),
            tx_repo=SqliteTransactionRepository(conn),
            loan_repo=SqliteLoanRepository(conn),
            import_repo=SqliteImportJobRepository(conn),
            audit_logger=audit,
        )
        acct = fin.create_account(actor, enterprise_id=ent.id, name="Vault Cash", account_type=AccountType.CASH)
        fin.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount="7777.77",
            occurred_on="2026-12-10",
            description="Confidential Milk Settlement",
        )
        return user.id, ent.id, device.id
    finally:
        close_engine(conn)


@pytest.mark.integration
class TestEncryptedDatabaseAndMigration:
    """Verifies zero-loss encryption migration, recovery, rotation, and password independence."""

    def test_lossless_migration_no_plaintext_leak_and_password_independence(
        self,
        tmp_path: Path,
    ) -> None:
        plaintext_db = tmp_path / "gramcred.db"
        encrypted_db = tmp_path / "gramcred.db.enc"
        backup_dir = tmp_path / "backups"
        user_id, ent_id, _ = _seed_plaintext_db(plaintext_db, tmp_path)

        # Confirm plaintext really contained sensitive strings before migration.
        assert b"Secret Rural Enterprise" in plaintext_db.read_bytes()

        km, _ = _build_km(tmp_path)
        report = migrate_plaintext_database(plaintext_db, encrypted_db, backup_dir, km)
        assert report.verified is True
        assert not plaintext_db.exists()
        assert Path(report.legacy_backup_path).is_file()
        assert Path(report.safety_backup_path).is_file()
        assert encrypted_db.is_file()

        # Verify encrypted DB container and safety backup contain zero plaintext leakage.
        enc_bytes = encrypted_db.read_bytes()
        safety_bytes = Path(report.safety_backup_path).read_bytes()
        assert b"Secret Rural Enterprise" not in enc_bytes
        assert b"Confidential Milk Settlement" not in enc_bytes
        assert b"Secret Rural Enterprise" not in safety_bytes

        # Refuses to overwrite an existing encrypted database.
        with pytest.raises(DatabaseMigrationError, match="Refusing to overwrite"):
            migrate_plaintext_database(Path(report.legacy_backup_path), encrypted_db, backup_dir, km)

        # Open encrypted vault, verify row integrity, change user login password, and reopen.
        vault = EncryptedDatabaseVault(encrypted_db, km)
        conn = vault.open()
        assert get_schema_version(conn) == report.schema_version
        ent_row = conn.execute("SELECT name FROM enterprises WHERE id = ?", (ent_id,)).fetchone()
        assert ent_row["name"] == "Secret Rural Enterprise"

        # Changing the user's password hash does NOT affect access to encrypted DB.
        new_hash = Argon2PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash_password(
            "BrandNewPassword456!"
        )
        SqliteUserRepository(conn).update_password_hash(user_id, new_hash, "2026-12-23T12:00:00Z")

        # Rotate Root Key and re-encrypt container to the new key.
        rot = km.rotate_root_key()
        vault.reencrypt_to_active_key()
        assert vault.loaded_key_id == rot.new_key_id
        vault.close(save=True)

        # Reopening with rotated keyring still reads all data cleanly.
        vault2 = EncryptedDatabaseVault(encrypted_db, km)
        conn2 = vault2.open()
        try:
            row2 = conn2.execute("SELECT name FROM enterprises WHERE id = ?", (ent_id,)).fetchone()
            assert row2["name"] == "Secret Rural Enterprise"
        finally:
            vault2.close(save=False)

    @pytest.mark.parametrize("phase", ["started", "safety_backup_verified", "container_verified"])
    def test_interrupted_migration_recovers_cleanly_without_data_loss(
        self,
        tmp_path: Path,
        phase: str,
    ) -> None:
        plaintext_db = tmp_path / "gramcred.db"
        encrypted_db = tmp_path / "gramcred.db.enc"
        backup_dir = tmp_path / "backups"
        _seed_plaintext_db(plaintext_db, tmp_path)
        km, _ = _build_km(tmp_path)

        with pytest.raises(RuntimeError, match="Simulated interruption"):
            migrate_plaintext_database(
                plaintext_db,
                encrypted_db,
                backup_dir,
                km,
                fail_after_phase=phase,
            )

        # Original plaintext DB must remain intact.
        assert plaintext_db.is_file()
        assert not encrypted_db.exists()

        status = recover_interrupted_migration(plaintext_db, encrypted_db, km)
        assert status == "cleaned_temp_kept_plaintext"
        assert plaintext_db.is_file()

        # Retry succeeds cleanly after recovery.
        report = migrate_plaintext_database(plaintext_db, encrypted_db, backup_dir, km)
        assert report.verified is True

    def test_corrupt_encrypted_db_rejected_on_open_and_recovered_during_migration(
        self,
        tmp_path: Path,
    ) -> None:
        plaintext_db = tmp_path / "gramcred.db"
        encrypted_db = tmp_path / "gramcred.db.enc"
        _seed_plaintext_db(plaintext_db, tmp_path)
        km, _ = _build_km(tmp_path)

        # Corrupt container alongside intact plaintext DB rolls back safely.
        encrypted_db.write_bytes(b"GCENC001CORRUPTED_GARBAGE")
        status = recover_interrupted_migration(plaintext_db, encrypted_db, km)
        assert status == "removed_corrupt_encrypted_kept_plaintext"
        assert plaintext_db.is_file()
        assert not encrypted_db.exists()

        # Vault refuses to open tampered encrypted file.
        encrypted_db.write_bytes(b"GCENC001CORRUPTED_GARBAGE")
        vault = EncryptedDatabaseVault(encrypted_db, km)
        with pytest.raises(EncryptionError):
            vault.open()


@pytest.mark.integration
class TestEncryptedBackupsAndDocumentVault:
    """Verifies AEAD-encrypted backups, tamper rejection, restore, and document vault."""

    def test_encrypted_backup_verify_tamper_rotate_and_restore(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        initialize_schema(db_connection)
        db_connection.execute(
            "INSERT INTO system_settings (key, value, description, updated_at) "
            "VALUES ('secret.note', 'SUPER_PRIVATE_LEDGER_TEXT', '', '2026-12-23T00:00:00Z')"
        )
        db_connection.commit()

        km, _ = _build_km(tmp_path)
        service = EncryptedBackupService(db_connection, tmp_path / "backups", km)
        record = service.create_backup(note="Encrypted checkpoint")
        assert record.encrypted is True
        assert record.verified is True

        backup_path = Path(record.file_path)
        raw_ct = backup_path.read_bytes()
        assert b"SUPER_PRIVATE_LEDGER_TEXT" not in raw_ct
        assert service.verify_backup(record.id) is True

        # Rotate key and re-encrypt backup cleanly.
        km.rotate_root_key()
        assert service.verify_backup(record.id) is True  # Still readable via retained key
        rotated_record = service.reencrypt_backup(record.id)
        assert service.verify_backup(rotated_record.id) is True

        # Mutate DB, restore encrypted backup, confirm data recovery.
        db_connection.execute("UPDATE system_settings SET value = 'CHANGED' WHERE key = 'secret.note'")
        db_connection.commit()
        restore_report = service.restore_backup(record.id)
        assert restore_report.integrity_ok is True
        assert restore_report.checksum_verified is True
        val = db_connection.execute(
            "SELECT value FROM system_settings WHERE key = 'secret.note'"
        ).fetchone()[0]
        assert val == "SUPER_PRIVATE_LEDGER_TEXT"

        # Tampered backup rejected cleanly.
        data = bytearray(backup_path.read_bytes())
        data[-2] ^= 0xFF
        backup_path.write_bytes(bytes(data))
        assert service.verify_backup(record.id) is False
        with pytest.raises(BackupVerificationError):
            service.restore_backup(record.id)

    def test_encrypted_document_vault_aad_rotation_and_legacy_migration(
        self,
        tmp_path: Path,
    ) -> None:
        km, _ = _build_km(tmp_path)
        vault_dir = tmp_path / "vault"
        store = EncryptedDocumentBlobStore(vault_dir, km)

        secret_pdf = b"%PDF-1.4 PRIVATE_LOAN_AGREEMENT_DATA"
        store.save_blob("doc-a", secret_pdf)
        store.save_blob("doc-b", b"OTHER_DOC")

        enc_a = (vault_dir / "doc-a.enc").read_bytes()
        assert b"PRIVATE_LOAN_AGREEMENT_DATA" not in enc_a
        assert store.read_blob("doc-a") == secret_pdf

        # Swapping ciphertext between doc-a and doc-b must fail AAD check.
        (vault_dir / "doc-b.enc").write_bytes(enc_a)
        with pytest.raises(EncryptionError):
            store.read_blob("doc-b")

        # Key rotation + re-encryption keeps document readable.
        km.rotate_root_key()
        store.reencrypt_blob("doc-a")
        assert store.read_blob("doc-a") == secret_pdf

        # Legacy plaintext .bin migrates cleanly to verified .enc and deletes .bin.
        legacy_path = vault_dir / "legacy-1.bin"
        legacy_path.write_bytes(b"LEGACY_RECEIPT_BYTES")
        assert store.migrate_plaintext_blob("legacy-1") is True
        assert not legacy_path.exists()
        assert store.read_blob("legacy-1") == b"LEGACY_RECEIPT_BYTES"
        assert b"LEGACY_RECEIPT_BYTES" not in (vault_dir / "legacy-1.enc").read_bytes()
