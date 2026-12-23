"""Security tests for key hierarchy, recovery key, rotation, AEAD container, and log redaction."""

from __future__ import annotations

import json
import logging
import sys
from typing import TYPE_CHECKING

import pytest
import structlog

from gramcred.infrastructure.config import AppConfig, LoggingConfig
from gramcred.infrastructure.logging import setup_logging
from gramcred.infrastructure.security import (
    CONTAINER_MAGIC,
    EncryptionError,
    InMemorySecretStore,
    KeyManager,
    KeyManagerError,
    WindowsDpapiSecretStore,
    decrypt_container_bytes,
    derive_subkey,
    encrypt_container_bytes,
    normalize_recovery_key,
)

if TYPE_CHECKING:
    from pathlib import Path


def _fast_km(tmp_path: Path, secret_store: InMemorySecretStore | WindowsDpapiSecretStore) -> KeyManager:
    """Create a KeyManager with fast Argon2id cost strictly for unit tests."""
    return KeyManager(
        tmp_path / "keys",
        secret_store,
        kdf_time_cost=1,
        kdf_memory_cost=8192,
        kdf_parallelism=1,
    )


class TestKeyHierarchyAndRecovery:
    """Verifies envelope keys, domain separation, DPAPI recovery, and rotation."""

    def test_domain_separated_subkeys_are_distinct(self, tmp_path: Path) -> None:
        store = InMemorySecretStore()
        km = _fast_km(tmp_path, store)
        kid, _ = km.initialize()
        _, rk = km.get_root_key()

        db_k = derive_subkey(rk, purpose="db", key_id=kid)
        bk_k = derive_subkey(rk, purpose="backup", key_id=kid)
        vt_k = derive_subkey(rk, purpose="vault", key_id=kid)
        sy_k = derive_subkey(rk, purpose="sync", key_id=kid)
        assert len({db_k, bk_k, vt_k, sy_k}) == 4

        # Keyring JSON never contains raw root key bytes.
        raw_json = km.keyring_path.read_text(encoding="utf-8")
        assert rk.hex() not in raw_json

    def test_recovery_key_restores_wiped_dpapi_slot(self, tmp_path: Path) -> None:
        store = InMemorySecretStore()
        km = _fast_km(tmp_path, store)
        kid, recovery_key = km.initialize()
        assert len(normalize_recovery_key(recovery_key)) == 32
        _, original_rk = km.get_root_key(kid)

        # Simulate wiped Windows profile (all DPAPI secrets gone).
        store.delete_secret(f"keyring.rk.{kid}")
        with pytest.raises(KeyManagerError):
            km.get_root_key(kid)

        # Wrong recovery key rejected.
        wrong_key = "A" * 52
        with pytest.raises(EncryptionError):
            km.unlock_with_recovery_key(wrong_key, key_id=kid)

        # Valid recovery key restores DPAPI slot seamlessly.
        assert km.rewrap_dpapi_with_recovery_key(recovery_key) == 1
        assert km.get_root_key(kid)[1] == original_rk

    def test_key_rotation_retains_historical_keys(self, tmp_path: Path) -> None:
        store = InMemorySecretStore()
        km = _fast_km(tmp_path, store)
        kid1, _ = km.initialize()
        old_ct = encrypt_container_bytes(b"secret-financial-data", key_manager=km, purpose="backup")

        rotation = km.rotate_root_key()
        assert rotation.previous_key_id == kid1
        assert rotation.new_key_id != kid1
        assert km.active_key_id == rotation.new_key_id
        assert set(rotation.retained_key_ids) == {kid1, rotation.new_key_id}

        # Historical ciphertext encrypted under kid1 still decrypts cleanly.
        recovered_kid, pt = decrypt_container_bytes(old_ct, key_manager=km, expected_purpose="backup")
        assert recovered_kid == kid1
        assert pt == b"secret-financial-data"

    @pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is win32-only")
    def test_dpapi_backed_keyring_round_trip(self, tmp_path: Path) -> None:
        store = WindowsDpapiSecretStore(tmp_path / "secrets")
        km = _fast_km(tmp_path, store)
        kid, recovery_key = km.initialize()
        _, rk1 = km.get_root_key(kid)
        _, rk2 = km.unlock_with_recovery_key(recovery_key, key_id=kid)
        assert rk1 == rk2


class TestAeadContainerSecurity:
    """Verifies bit-flip, truncation, trailing bytes, and purpose-swap detection."""

    def test_multi_chunk_round_trip_and_tamper_modes(self, tmp_path: Path) -> None:
        km = _fast_km(tmp_path, InMemorySecretStore())
        km.initialize()
        payload = b"INCOME:999999;" * 200  # Multi-chunk when chunk_size=512

        container = encrypt_container_bytes(
            payload,
            key_manager=km,
            purpose="db",
            chunk_size=512,
        )
        assert container.startswith(CONTAINER_MAGIC)
        assert b"INCOME:999999" not in container

        _, decrypted = decrypt_container_bytes(container, key_manager=km, expected_purpose="db")
        assert decrypted == payload

        # Purpose swap rejected (e.g., presenting db container as backup).
        with pytest.raises(EncryptionError, match="purpose mismatch"):
            decrypt_container_bytes(container, key_manager=km, expected_purpose="backup")

        # Single-bit flip rejected.
        flipped = bytearray(container)
        flipped[-1] ^= 0x01
        with pytest.raises(EncryptionError):
            decrypt_container_bytes(bytes(flipped), key_manager=km, expected_purpose="db")

        # Truncation rejected.
        with pytest.raises(EncryptionError):
            decrypt_container_bytes(container[:-40], key_manager=km, expected_purpose="db")

        # Trailing garbage rejected.
        with pytest.raises(EncryptionError):
            decrypt_container_bytes(container + b"EXTRA", key_manager=km, expected_purpose="db")


class TestLogRedaction:
    """Verifies sensitive keys and financial fields never leak into JSON log files."""

    def test_redacts_secrets_and_financial_fields_recursively(self, tmp_path: Path) -> None:
        cfg = AppConfig(
            data_dir=tmp_path / "logtest",
            logging=LoggingConfig(level="INFO", log_to_file=True, json_format=True),
        )
        try:
            logger = setup_logging(cfg)
            logger.info(
                "audit.probe",
                password="PlainPassword123!",
                access_token="tok_secret_xyz",
                recovery_key="ABCD-EFGH",
                amount_minor=543210,
                nested={"balance_minor": 99999, "safe_label": "ok"},
            )
            for h in logging.getLogger().handlers:
                h.flush()

            text = cfg.log_path.read_text(encoding="utf-8")
            for forbidden in (
                "PlainPassword123!",
                "tok_secret_xyz",
                "ABCD-EFGH",
                "543210",
                "99999",
            ):
                assert forbidden not in text

            payload = json.loads(text.strip().splitlines()[-1])
            assert payload["password"] == "[REDACTED]"
            assert payload["access_token"] == "[REDACTED]"
            assert payload["recovery_key"] == "[REDACTED]"
            assert payload["amount_minor"] == "[REDACTED]"
            assert payload["nested"]["balance_minor"] == "[REDACTED]"
            assert payload["nested"]["safe_label"] == "ok"
        finally:
            root = logging.getLogger()
            for h in list(root.handlers):
                h.close()
                root.removeHandler(h)
            structlog.reset_defaults()
