"""Integration tests for AuthService, sessions, throttling, MFA, RBAC, and device revoke."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from gramcred.application.auth_service import AuthService
from gramcred.domain.entities.identity import (
    AccountThrottledError,
    AuthenticationError,
    AuthorizationError,
    DeviceRevokedError,
    Permission,
    Role,
    SessionExpiredError,
)
from gramcred.domain.ports.identity import MfaProvider
from gramcred.infrastructure.database.engine import initialize_schema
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
    InMemorySecretStore,
)

if TYPE_CHECKING:
    import sqlite3


class _StubMfaProvider(MfaProvider):
    """Minimal MFA provider for testing second-factor enforcement."""

    @property
    def method_name(self) -> str:
        return "totp"

    def is_enrolled(self, user_id: str) -> bool:
        return True

    def verify_code(self, user_id: str, code: str) -> bool:
        return code == "123456"


def _build_auth(
    conn: sqlite3.Connection,
    *,
    mfa_provider: MfaProvider | None = None,
) -> tuple[AuthService, str, SqliteAuditLogger]:
    initialize_schema(conn)
    device_repo = SqliteDeviceRepository(conn)
    secret_store = InMemorySecretStore()
    device = DeviceIdentityManager(device_repo, secret_store).ensure_device("Test PC")
    audit = SqliteAuditLogger(conn)
    service = AuthService(
        user_repo=SqliteUserRepository(conn),
        device_repo=device_repo,
        session_repo=SqliteSessionRepository(conn),
        attempt_tracker=SqliteLoginAttemptTracker(conn),
        password_hasher=Argon2PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1),
        audit_logger=audit,
        mfa_provider=mfa_provider,
    )
    return service, device.id, audit


@pytest.mark.integration
class TestAuthServiceFlows:
    """End-to-end authentication, authorization, and revocation tests."""

    def test_bootstrap_login_token_hashing_rotation_and_logout(
        self,
        db_connection: sqlite3.Connection,
    ) -> None:
        auth, device_id, _ = _build_auth(db_connection)
        t0 = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)

        owner = auth.create_user(
            username="owner",
            display_name="Primary Owner",
            password="StrongOwnerPassword!",
            roles=frozenset({Role.OWNER}),
        )
        assert owner.roles == frozenset({Role.OWNER})

        # Unauthenticated creation of a second user is blocked.
        with pytest.raises(AuthorizationError):
            auth.create_user(
                username="intruder",
                display_name="Intruder",
                password="StrongPassword123!",
                roles=frozenset({Role.ADMINISTRATOR}),
            )

        result = auth.authenticate(
            username="owner",
            password="StrongOwnerPassword!",
            device_id=device_id,
            now=t0,
        )

        # Plaintext tokens must NEVER be stored in SQLite.
        row = db_connection.execute(
            "SELECT token_hash, refresh_token_hash FROM sessions WHERE id = ?",
            (result.context.session_id,),
        ).fetchone()
        assert row["token_hash"] != result.access_token
        assert row["refresh_token_hash"] != result.refresh_token

        ctx = auth.validate_session(result.access_token, now=t0 + timedelta(minutes=5))
        assert ctx.user_id == owner.id

        # Access token expires after 15 minutes.
        with pytest.raises(SessionExpiredError):
            auth.validate_session(result.access_token, now=t0 + timedelta(minutes=16))

        # Rotating refresh token invalidates the previous pair.
        rotated = auth.refresh_session(result.refresh_token, now=t0 + timedelta(minutes=16))
        with pytest.raises(SessionExpiredError):
            auth.refresh_session(result.refresh_token, now=t0 + timedelta(minutes=17))
        auth.validate_session(rotated.access_token, now=t0 + timedelta(minutes=20))

        # Logout revokes the active session.
        auth.logout(rotated.access_token)
        with pytest.raises(SessionExpiredError):
            auth.validate_session(rotated.access_token, now=t0 + timedelta(minutes=21))

    def test_unauthorized_role_is_blocked_and_audited(
        self,
        db_connection: sqlite3.Connection,
    ) -> None:
        auth, device_id, audit = _build_auth(db_connection)
        owner = auth.create_user(
            username="owner",
            display_name="Owner",
            password="StrongOwnerPassword!",
            roles=frozenset({Role.OWNER}),
        )
        owner_ctx = auth.authenticate(
            username="owner",
            password="StrongOwnerPassword!",
            device_id=device_id,
        ).context

        auditor = auth.create_user(
            username="auditor",
            display_name="Auditor",
            password="StrongAuditorPassword!",
            roles=frozenset({Role.READ_ONLY_AUDITOR}),
            actor=owner_ctx,
        )
        auditor_ctx = auth.authenticate(
            username="auditor",
            password="StrongAuditorPassword!",
            device_id=device_id,
        ).context

        assert auth.require_permission(auditor_ctx, Permission.AUDIT_READ).user_id == auditor.id
        with pytest.raises(AuthorizationError):
            auth.require_permission(auditor_ctx, Permission.FINANCIAL_WRITE)
        with pytest.raises(AuthorizationError):
            auth.revoke_device(auditor_ctx, device_id)
        with pytest.raises(AuthorizationError):
            auth.assign_roles(auditor_ctx, owner.id, frozenset({Role.READ_ONLY_AUDITOR}))

        denied = audit.list_events(event_type="auth.access_denied")
        assert len(denied) == 3

    def test_progressive_throttling_and_device_spray_protection(
        self,
        db_connection: sqlite3.Connection,
    ) -> None:
        auth, device_id, _ = _build_auth(db_connection)
        auth.create_user(
            username="alice",
            display_name="Alice",
            password="CorrectPassword123!",
            roles=frozenset({Role.MANAGER}),
        )
        t0 = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)

        # Two rapid failures stay below delay threshold; third immediate attempt triggers cooldown.
        for offset in (0, 1):
            with pytest.raises(AuthenticationError):
                auth.authenticate(
                    username="alice",
                    password="WrongPassword!",
                    device_id=device_id,
                    now=t0 + timedelta(seconds=offset),
                )

        # Account throttle triggers for alice.
        with pytest.raises(AccountThrottledError):
            auth.authenticate(
                username="alice",
                password="CorrectPassword123!",
                device_id=device_id,
                now=t0 + timedelta(seconds=2),
            )

        # Device-level throttle also blocks spraying a different username from the same device.
        with pytest.raises(AccountThrottledError):
            auth.authenticate(
                username="different_user",
                password="SomePassword123!",
                device_id=device_id,
                now=t0 + timedelta(seconds=2),
            )

        # Not permanently locked out: succeeds once cooldown elapses.
        ok = auth.authenticate(
            username="alice",
            password="CorrectPassword123!",
            device_id=device_id,
            now=t0 + timedelta(seconds=20),
        )
        assert ok.context.username == "alice"

    def test_mfa_enforcement_and_device_revocation(
        self,
        db_connection: sqlite3.Connection,
    ) -> None:
        auth, device_id, audit = _build_auth(db_connection, mfa_provider=_StubMfaProvider())
        auth.create_user(
            username="owner",
            display_name="Owner",
            password="StrongOwnerPassword!",
            roles=frozenset({Role.OWNER}),
            mfa_enabled=True,
        )

        # Missing or wrong MFA code fails.
        with pytest.raises(AuthenticationError, match="MFA"):
            auth.authenticate(
                username="owner",
                password="StrongOwnerPassword!",
                device_id=device_id,
            )

        res = auth.authenticate(
            username="owner",
            password="StrongOwnerPassword!",
            device_id=device_id,
            mfa_code="123456",
        )
        assert res.context.username == "owner"

        # Revoking the device cascades to revoke all active sessions on it.
        revoked_count = auth.revoke_device(res.context, device_id)
        assert revoked_count == 1
        with pytest.raises(SessionExpiredError):
            auth.validate_session(res.access_token)
        with pytest.raises(DeviceRevokedError):
            auth.authenticate(
                username="owner",
                password="StrongOwnerPassword!",
                device_id=device_id,
                mfa_code="123456",
            )

        assert len(audit.list_events(event_type="device.revoked")) == 1
