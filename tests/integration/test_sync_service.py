"""Integration tests for client-side AES-256-GCM encryption, sync outbox, and conflicts."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from gramcred.application.sync_service import (
    PushResult,
    SyncEventRecord,
    SyncService,
    SyncTransport,
)
from gramcred.domain.entities.identity import (
    AuthenticatedContext,
    Role,
    permissions_for_roles,
)
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.security import InMemorySecretStore
from gramcred.infrastructure.security.encryption import AesGcmEncryptor, EncryptionError

if TYPE_CHECKING:
    import sqlite3


class _FailingTransport(SyncTransport):
    def push(self, events: list[SyncEventRecord]) -> PushResult:
        raise ConnectionError("Cloud unreachable")


class _MixedTransport(SyncTransport):
    def push(self, events: list[SyncEventRecord]) -> PushResult:
        accepted = (events[0].id,) if events else ()
        conflicts = ((events[1].id, events[1].payload_enc),) if len(events) > 1 else ()
        return PushResult(accepted_ids=accepted, conflicts=conflicts)


@pytest.mark.integration
class TestEncryptedSync:
    """Verifies E2EE outbox encryption, AAD binding, backoff retries, and conflicts."""

    def test_encrypt_decrypt_aad_binding_and_tamper_detection(self) -> None:
        enc = AesGcmEncryptor.from_secret_store(InMemorySecretStore())
        ct = enc.encrypt_bytes(b'{"amount_minor":1000}', aad=b"evt-1")
        assert b"1000".decode("ascii") not in ct
        assert enc.decrypt_bytes(ct, aad=b"evt-1") == b'{"amount_minor":1000}'

        # Swapping AAD fails authenticated decryption.
        with pytest.raises(EncryptionError):
            enc.decrypt_bytes(ct, aad=b"evt-2")

    def test_outbox_retry_conflict_preservation_and_resolution(
        self,
        db_connection: sqlite3.Connection,
    ) -> None:
        initialize_schema(db_connection)
        audit = SqliteAuditLogger(db_connection)
        enc = AesGcmEncryptor.from_secret_store(InMemorySecretStore())
        owner = AuthenticatedContext(
            session_id="s-1",
            user_id="u-1",
            username="owner",
            display_name="Owner",
            device_id="dev-1",
            roles=frozenset({Role.OWNER}),
            permissions=permissions_for_roles({Role.OWNER}),
        )

        # Offline queue & decrypt round-trip.
        offline_sync = SyncService(
            conn=db_connection,
            encryptor=enc,
            audit_logger=audit,
            transport=_FailingTransport(),
        )
        e1 = offline_sync.enqueue_event(
            entity_type="transaction",
            entity_id="tx-1",
            operation="create",
            version=1,
            device_id="dev-1",
            payload={"amount_minor": 50000, "secret_note": "milk sale"},
        )
        e2 = offline_sync.enqueue_event(
            entity_type="transaction",
            entity_id="tx-2",
            operation="create",
            version=1,
            device_id="dev-1",
            payload={"amount_minor": 90000, "secret_note": "seed purchase"},
        )
        assert "milk sale" not in e1.payload_enc
        assert offline_sync.decrypt_event_payload(e1)["amount_minor"] == 50000

        # Failed push schedules retry backoff.
        fail_res = offline_sync.push_pending()
        assert fail_res == {"synced": 0, "conflicts": 0, "failed": 2}
        row = db_connection.execute(
            "SELECT sync_state, attempts, next_retry_at FROM sync_events WHERE id = ?",
            (e1.id,),
        ).fetchone()
        assert row["sync_state"] == "retry"
        assert row["attempts"] == 1
        assert row["next_retry_at"] is not None

        # Mixed transport accepts e1 and flags conflict on e2 without silent overwrite.
        online_sync = SyncService(
            conn=db_connection,
            encryptor=enc,
            audit_logger=audit,
            transport=_MixedTransport(),
        )
        ok_res = online_sync.push_pending()
        assert ok_res == {"synced": 1, "conflicts": 1, "failed": 0}

        conflicts = online_sync.list_open_conflicts()
        assert len(conflicts) == 1
        assert conflicts[0].event_id == e2.id

        assert online_sync.resolve_conflict(owner, conflicts[0].id, resolution="keep_local") is True
        assert online_sync.list_open_conflicts() == []
