"""Unit tests for RBAC matrix, Argon2id hashing, and Ed25519 device identity."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from gramcred.domain.entities.identity import Permission, Role, has_permission
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.database.identity_repositories import SqliteDeviceRepository
from gramcred.infrastructure.security import (
    Argon2PasswordHasher,
    DeviceIdentityManager,
    InMemorySecretStore,
)

if TYPE_CHECKING:
    import sqlite3


class TestRbacMatrix:
    """Verifies least-privilege guarantees for initial roles (FR-002)."""

    def test_owner_has_all_permissions(self) -> None:
        for perm in Permission:
            assert has_permission({Role.OWNER}, perm)

    def test_read_only_auditor_cannot_mutate(self) -> None:
        assert has_permission({Role.READ_ONLY_AUDITOR}, Permission.AUDIT_READ)
        assert has_permission({Role.READ_ONLY_AUDITOR}, Permission.FINANCIAL_READ)
        assert not has_permission({Role.READ_ONLY_AUDITOR}, Permission.FINANCIAL_WRITE)
        assert not has_permission({Role.READ_ONLY_AUDITOR}, Permission.USER_MANAGE)
        assert not has_permission({Role.READ_ONLY_AUDITOR}, Permission.DEVICE_MANAGE)

    def test_field_officer_cannot_manage_security_or_backups(self) -> None:
        assert has_permission({Role.FIELD_OFFICER}, Permission.ENTERPRISE_CREATE)
        assert not has_permission({Role.FIELD_OFFICER}, Permission.ROLE_ASSIGN)
        assert not has_permission({Role.FIELD_OFFICER}, Permission.BACKUP_MANAGE)


class TestArgon2PasswordHasher:
    """Tests for Argon2id password hashing adapter."""

    def test_hashes_verifies_and_rejects_wrong_password(self) -> None:
        # Use low cost strictly for fast unit tests.
        hasher = Argon2PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1)
        hashed = hasher.hash_password("correct-horse-battery-staple")
        assert hashed.startswith("$argon2id$")
        assert hasher.verify_password("correct-horse-battery-staple", hashed) is True
        assert hasher.verify_password("wrong-password", hashed) is False
        assert hasher.verify_password("x", "not-a-valid-hash") is False

    def test_detects_rehash_when_parameters_increase(self) -> None:
        weak = Argon2PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1)
        strong = Argon2PasswordHasher(time_cost=2, memory_cost=16384, parallelism=1)
        hashed = weak.hash_password("strong-passphrase-123")
        assert strong.needs_rehash(hashed) is True
        assert weak.needs_rehash(hashed) is False

    def test_rejects_empty_password(self) -> None:
        hasher = Argon2PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1)
        with pytest.raises(ValueError, match="empty"):
            hasher.hash_password("")


class TestDeviceIdentityManager:
    """Tests for Ed25519 device key pair generation and signing."""

    def test_generates_persists_and_verifies_signatures(
        self,
        db_connection: sqlite3.Connection,
    ) -> None:
        initialize_schema(db_connection)
        device_repo = SqliteDeviceRepository(db_connection)
        secret_store = InMemorySecretStore()
        manager = DeviceIdentityManager(device_repo, secret_store)

        device = manager.ensure_device("Field Laptop")
        assert device.is_active
        assert device.key_algorithm == "Ed25519"
        assert "BEGIN PUBLIC KEY" in device.public_key_pem
        assert "PRIVATE KEY" not in device.public_key_pem

        # Calling again returns the same registered device.
        same = manager.ensure_device("Field Laptop")
        assert same.id == device.id

        # Private key signs cleanly; tampering breaks verification.
        payload = b"sync-batch-digest-001"
        sig = manager.sign(payload)
        assert manager.verify_signature(device.public_key_pem, payload, sig) is True
        assert manager.verify_signature(device.public_key_pem, b"tampered", sig) is False
