"""Application authentication, session lifecycle, and RBAC authorization service.

Enforces defense-in-depth rules from docs/07_SECURITY_ARCHITECTURE.md:
- Argon2id password verification with transparent rehashing
- Non-permanent progressive login throttling (per-account + per-device)
- Short-lived opaque access tokens & single-use rotating refresh tokens
- Only SHA-256 hashes of tokens persisted in storage
- Device trust checks and cascading session revocation on device revoke
- Pluggable MFA provider interface
- Append-only audit events for all security-sensitive actions
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import structlog

from gramcred.domain.entities.identity import (
    AccountThrottledError,
    AuthenticatedContext,
    AuthenticationError,
    AuthorizationError,
    AuthResult,
    DeviceRevokedError,
    Permission,
    Role,
    Session,
    SessionExpiredError,
    User,
    permissions_for_roles,
)
from gramcred.domain.value_objects import new_id, utc_now_iso

if TYPE_CHECKING:
    from gramcred.domain.ports import AuditLogger
    from gramcred.domain.ports.identity import (
        DeviceRepository,
        LoginAttemptTracker,
        MfaProvider,
        PasswordHasher,
        SessionRepository,
        UserRepository,
    )

logger = structlog.get_logger("gramcred.auth")

_MIN_PASSWORD_LENGTH = 10
_THROTTLE_WINDOW_MINUTES = 15
# Progressive non-permanent cooldown schedule (seconds) indexed by failure count.
_BACKOFF_SCHEDULE_SECONDS = (0, 0, 2, 5, 15, 30, 60)


def _hash_token(token: str) -> str:
    """Return the lowercase hex SHA-256 digest of an opaque session token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _parse_utc_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _format_utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class AuthService:
    """Orchestrates identity, sessions, RBAC enforcement, and security auditing."""

    def __init__(
        self,
        *,
        user_repo: UserRepository,
        device_repo: DeviceRepository,
        session_repo: SessionRepository,
        attempt_tracker: LoginAttemptTracker,
        password_hasher: PasswordHasher,
        audit_logger: AuditLogger,
        mfa_provider: MfaProvider | None = None,
        access_token_ttl: timedelta = timedelta(minutes=15),
        refresh_token_ttl: timedelta = timedelta(days=7),
    ) -> None:
        self._user_repo = user_repo
        self._device_repo = device_repo
        self._session_repo = session_repo
        self._attempt_tracker = attempt_tracker
        self._password_hasher = password_hasher
        self._audit_logger = audit_logger
        self._mfa_provider = mfa_provider
        self._access_token_ttl = access_token_ttl
        self._refresh_token_ttl = refresh_token_ttl
        # Dummy hash mitigates username-enumeration timing differences.
        self._dummy_hash = self._password_hasher.hash_password("gramcred-timing-dummy-value")

    def has_users(self) -> bool:
        """Return True if at least one user account exists."""
        return self._user_repo.count_users() > 0

    def create_user(
        self,
        *,
        username: str,
        display_name: str,
        password: str,
        roles: frozenset[Role],
        email: str = "",
        mfa_enabled: bool = False,
        actor: AuthenticatedContext | None = None,
    ) -> User:
        """Create a new user account.

        Bootstrapping the very first account is allowed without an actor session.
        All subsequent user creation requires ``Permission.USER_MANAGE``.
        """
        existing_count = self._user_repo.count_users()
        if existing_count > 0:
            if actor is None:
                raise AuthorizationError("Authentication required to create users")
            self.require_permission(actor, Permission.USER_MANAGE)
            actor_label = f"user:{actor.user_id}"
        else:
            actor_label = "system:bootstrap"

        normalized_username = username.strip()
        if not normalized_username:
            raise ValueError("Username must not be empty")
        if len(password) < _MIN_PASSWORD_LENGTH:
            raise ValueError(f"Password must be at least {_MIN_PASSWORD_LENGTH} characters")
        if not roles:
            raise ValueError("At least one role must be assigned")
        if self._user_repo.get_by_username(normalized_username) is not None:
            raise ValueError(f"Username already exists: {normalized_username}")

        now = utc_now_iso()
        user = User(
            id=new_id(),
            username=normalized_username,
            display_name=display_name.strip() or normalized_username,
            email=email.strip(),
            password_hash=self._password_hasher.hash_password(password),
            roles=roles,
            is_active=True,
            mfa_enabled=mfa_enabled,
            created_at=now,
            updated_at=now,
        )
        self._user_repo.create(user)
        self._audit_logger.record(
            event_type="user.created",
            actor=actor_label,
            entity_type="user",
            entity_id=user.id,
            summary=f"Created user '{user.username}'",
            metadata={"roles": sorted(r.value for r in roles)},
        )
        return user

    def authenticate(
        self,
        *,
        username: str,
        password: str,
        device_id: str,
        mfa_code: str | None = None,
        now: datetime | None = None,
    ) -> AuthResult:
        """Authenticate a user on a trusted device and issue short-lived tokens."""
        current_time = now.astimezone(UTC) if now is not None else datetime.now(UTC)
        now_iso = _format_utc_iso(current_time)
        normalized_username = username.strip()

        # 1. Check progressive non-permanent throttling (account + device).
        self._check_throttle(normalized_username, device_id, current_time)

        # 2. Verify device trust & revocation state.
        device = self._device_repo.get_by_id(device_id)
        if device is None or not device.is_active:
            self._audit_logger.record(
                event_type="auth.device_rejected",
                actor=f"username:{normalized_username}",
                entity_type="device",
                entity_id=device_id,
                summary="Sign-in rejected for untrusted or revoked device",
            )
            raise DeviceRevokedError("Device is untrusted or has been revoked")

        # 3. Verify credentials with constant-path Argon2id check.
        user = self._user_repo.get_by_username(normalized_username)
        target_hash = user.password_hash if user is not None else self._dummy_hash
        password_ok = self._password_hasher.verify_password(password, target_hash)

        if user is None or not user.is_active or not password_ok:
            self._attempt_tracker.record_attempt(
                attempt_id=new_id(),
                username=normalized_username,
                device_id=device_id,
                succeeded=False,
                attempted_at=now_iso,
            )
            self._audit_logger.record(
                event_type="auth.login_failed",
                actor=f"username:{normalized_username}",
                entity_type="device",
                entity_id=device_id,
                summary="Failed sign-in attempt",
            )
            raise AuthenticationError("Invalid credentials")

        # 4. Verify MFA if enabled on the account.
        if user.mfa_enabled and (
            self._mfa_provider is None
            or not mfa_code
            or not self._mfa_provider.verify_code(user.id, mfa_code)
        ):
            self._attempt_tracker.record_attempt(
                attempt_id=new_id(),
                username=normalized_username,
                device_id=device_id,
                succeeded=False,
                attempted_at=now_iso,
            )
            self._audit_logger.record(
                event_type="auth.mfa_failed",
                actor=f"user:{user.id}",
                entity_type="device",
                entity_id=device_id,
                summary="MFA verification failed",
            )
            raise AuthenticationError("MFA verification required")

        # 5. Transparently upgrade Argon2id hash if cost parameters increased.
        if self._password_hasher.needs_rehash(user.password_hash):
            new_hash = self._password_hasher.hash_password(password)
            self._user_repo.update_password_hash(user.id, new_hash, now_iso)

        # 6. Record success, update device last-seen, issue hashed session tokens.
        self._attempt_tracker.record_attempt(
            attempt_id=new_id(),
            username=normalized_username,
            device_id=device_id,
            succeeded=True,
            attempted_at=now_iso,
        )
        self._device_repo.touch_last_seen(device_id, now_iso)

        access_token = secrets.token_urlsafe(32)
        refresh_token = secrets.token_urlsafe(32)
        expires_at = _format_utc_iso(current_time + self._access_token_ttl)
        refresh_expires_at = _format_utc_iso(current_time + self._refresh_token_ttl)

        session = Session(
            id=new_id(),
            user_id=user.id,
            device_id=device_id,
            token_hash=_hash_token(access_token),
            refresh_token_hash=_hash_token(refresh_token),
            expires_at=expires_at,
            refresh_expires_at=refresh_expires_at,
            created_at=now_iso,
            revoked_at=None,
        )
        self._session_repo.create(session)
        self._audit_logger.record(
            event_type="auth.login_succeeded",
            actor=f"user:{user.id}",
            entity_type="session",
            entity_id=session.id,
            summary=f"User '{user.username}' signed in",
            metadata={"device_id": device_id},
        )
        logger.info("auth.login_succeeded", user_id=user.id, device_id=device_id)

        context = self._build_context(session, user)
        return AuthResult(
            context=context,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
            refresh_expires_at=refresh_expires_at,
        )

    def validate_session(
        self,
        access_token: str,
        *,
        now: datetime | None = None,
    ) -> AuthenticatedContext:
        """Validate an access token and return the verified ``AuthenticatedContext``."""
        current_time = now.astimezone(UTC) if now is not None else datetime.now(UTC)
        session = self._session_repo.get_by_token_hash(_hash_token(access_token))
        if session is None or session.revoked_at is not None:
            raise SessionExpiredError("Session is invalid or revoked")
        if _parse_utc_iso(session.expires_at) <= current_time:
            raise SessionExpiredError("Session has expired")

        device = self._device_repo.get_by_id(session.device_id)
        if device is None or not device.is_active:
            raise DeviceRevokedError("Device is untrusted or has been revoked")

        user = self._user_repo.get_by_id(session.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("User account is inactive")

        return self._build_context(session, user)

    def refresh_session(
        self,
        refresh_token: str,
        *,
        now: datetime | None = None,
    ) -> AuthResult:
        """Rotate a valid refresh token into a new single-use token pair."""
        current_time = now.astimezone(UTC) if now is not None else datetime.now(UTC)
        session = self._session_repo.get_by_refresh_hash(_hash_token(refresh_token))
        if session is None or session.revoked_at is not None:
            raise SessionExpiredError("Refresh token is invalid or revoked")
        if _parse_utc_iso(session.refresh_expires_at) <= current_time:
            raise SessionExpiredError("Refresh token has expired")

        device = self._device_repo.get_by_id(session.device_id)
        if device is None or not device.is_active:
            raise DeviceRevokedError("Device is untrusted or has been revoked")

        user = self._user_repo.get_by_id(session.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("User account is inactive")

        new_access = secrets.token_urlsafe(32)
        new_refresh = secrets.token_urlsafe(32)
        expires_at = _format_utc_iso(current_time + self._access_token_ttl)
        refresh_expires_at = _format_utc_iso(current_time + self._refresh_token_ttl)

        rotated = self._session_repo.rotate(
            session.id,
            new_token_hash=_hash_token(new_access),
            new_refresh_token_hash=_hash_token(new_refresh),
            expires_at=expires_at,
            refresh_expires_at=refresh_expires_at,
        )
        if not rotated:
            raise SessionExpiredError("Session could not be rotated")

        return AuthResult(
            context=self._build_context(session, user),
            access_token=new_access,
            refresh_token=new_refresh,
            expires_at=expires_at,
            refresh_expires_at=refresh_expires_at,
        )

    def logout(self, access_token: str) -> None:
        """Revoke the session associated with ``access_token``."""
        session = self._session_repo.get_by_token_hash(_hash_token(access_token))
        if session is None:
            return
        now_iso = utc_now_iso()
        if self._session_repo.revoke(session.id, now_iso):
            self._audit_logger.record(
                event_type="auth.logout",
                actor=f"user:{session.user_id}",
                entity_type="session",
                entity_id=session.id,
                summary="User signed out",
            )

    def revoke_device(self, actor: AuthenticatedContext, device_id: str) -> int:
        """Revoke a device and cascade-revoke all of its active sessions."""
        self.require_permission(actor, Permission.DEVICE_MANAGE)
        now_iso = utc_now_iso()
        self._device_repo.revoke(device_id, now_iso)
        revoked_sessions = self._session_repo.revoke_all_for_device(device_id, now_iso)
        self._audit_logger.record(
            event_type="device.revoked",
            actor=f"user:{actor.user_id}",
            entity_type="device",
            entity_id=device_id,
            summary=f"Revoked device {device_id}",
            metadata={"revoked_sessions": revoked_sessions},
        )
        return revoked_sessions

    def assign_roles(
        self,
        actor: AuthenticatedContext,
        user_id: str,
        roles: frozenset[Role],
    ) -> User:
        """Replace a user's roles after verifying ``ROLE_ASSIGN`` permission."""
        self.require_permission(actor, Permission.ROLE_ASSIGN)
        if not roles:
            raise ValueError("At least one role must be assigned")
        target = self._user_repo.get_by_id(user_id)
        if target is None:
            raise ValueError(f"Unknown user ID: {user_id}")

        now_iso = utc_now_iso()
        self._user_repo.set_roles(user_id, roles, now_iso)
        self._audit_logger.record(
            event_type="role.assigned",
            actor=f"user:{actor.user_id}",
            entity_type="user",
            entity_id=user_id,
            summary=f"Updated roles for user '{target.username}'",
            metadata={"roles": sorted(r.value for r in roles)},
        )
        updated = self._user_repo.get_by_id(user_id)
        if updated is None:
            raise RuntimeError("User disappeared after role update")
        return updated

    def require_permission(
        self,
        actor: AuthenticatedContext,
        permission: Permission,
    ) -> AuthenticatedContext:
        """Ensure ``actor`` holds ``permission`` or raise ``AuthorizationError``."""
        if permission not in actor.permissions:
            self._audit_logger.record(
                event_type="auth.access_denied",
                actor=f"user:{actor.user_id}",
                entity_type="permission",
                entity_id=permission.value,
                summary=f"Denied permission '{permission.value}' to '{actor.username}'",
            )
            raise AuthorizationError(f"Missing required permission: {permission.value}")
        return actor

    def _check_throttle(self, username: str, device_id: str, current_time: datetime) -> None:
        since_iso = _format_utc_iso(current_time - timedelta(minutes=_THROTTLE_WINDOW_MINUTES))
        account_failures = self._attempt_tracker.recent_failures(username, since_iso)
        device_failures = self._attempt_tracker.recent_device_failures(device_id, since_iso)

        candidates: list[tuple[int, str]] = []
        account_last = self._attempt_tracker.latest_failure_at(username)
        if account_last is not None:
            candidates.append((account_failures, account_last))
        device_last = self._attempt_tracker.latest_device_failure_at(device_id)
        if device_last is not None:
            candidates.append((device_failures, device_last))

        remaining = 0
        for failures, last_failure_iso in candidates:
            idx = min(failures, len(_BACKOFF_SCHEDULE_SECONDS) - 1)
            delay_seconds = _BACKOFF_SCHEDULE_SECONDS[idx]
            if delay_seconds <= 0:
                continue
            elapsed = (current_time - _parse_utc_iso(last_failure_iso)).total_seconds()
            remaining = max(remaining, int(delay_seconds - elapsed))

        if remaining > 0:
            self._audit_logger.record(
                event_type="auth.login_throttled",
                actor=f"username:{username}",
                entity_type="device",
                entity_id=device_id,
                summary=f"Progressive throttle active ({remaining}s remaining)",
                metadata={"account_failures": account_failures, "device_failures": device_failures},
            )
            raise AccountThrottledError(retry_after_seconds=remaining)

    @staticmethod
    def _build_context(session: Session, user: User) -> AuthenticatedContext:
        return AuthenticatedContext(
            session_id=session.id,
            user_id=user.id,
            username=user.username,
            display_name=user.display_name,
            device_id=session.device_id,
            roles=user.roles,
            permissions=permissions_for_roles(user.roles),
        )
