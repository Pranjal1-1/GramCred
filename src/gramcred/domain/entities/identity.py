"""Identity, RBAC, session, and device domain entities.

No framework dependencies. Implements the role model from docs/02_SRS.md (FR-002)
and defense-in-depth identity principles from docs/07_SECURITY_ARCHITECTURE.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


class Role(StrEnum):
    """Initial application roles per FR-002."""

    OWNER = "owner"
    ADMINISTRATOR = "administrator"
    MANAGER = "manager"
    FIELD_OFFICER = "field_officer"
    ANALYST = "analyst"
    ENTERPRISE_USER = "enterprise_user"
    READ_ONLY_AUDITOR = "read_only_auditor"


class Permission(StrEnum):
    """Fine-grained RBAC permissions."""

    WORKSPACE_MANAGE = "workspace:manage"
    USER_MANAGE = "user:manage"
    ROLE_ASSIGN = "role:assign"
    DEVICE_MANAGE = "device:manage"
    SETTINGS_MANAGE = "settings:manage"
    BACKUP_MANAGE = "backup:manage"
    AUDIT_READ = "audit:read"

    ENTERPRISE_CREATE = "enterprise:create"
    ENTERPRISE_READ = "enterprise:read"
    ENTERPRISE_UPDATE = "enterprise:update"
    ENTERPRISE_ARCHIVE = "enterprise:archive"
    ENTERPRISE_ASSIGN = "enterprise:assign"

    FINANCIAL_READ = "financial:read"
    FINANCIAL_WRITE = "financial:write"
    FINANCIAL_CORRECT = "financial:correct"
    FINANCIAL_IMPORT = "financial:import"

    FORECAST_READ = "forecast:read"
    FORECAST_RUN = "forecast:run"

    RISK_READ = "risk:read"
    RISK_CONFIGURE = "risk:configure"

    REPORT_READ = "report:read"
    REPORT_EXPORT = "report:export"


_ALL_PERMISSIONS: frozenset[Permission] = frozenset(Permission)

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: _ALL_PERMISSIONS,
    Role.ADMINISTRATOR: _ALL_PERMISSIONS - {Permission.WORKSPACE_MANAGE},
    Role.MANAGER: frozenset(
        {
            Permission.ENTERPRISE_CREATE,
            Permission.ENTERPRISE_READ,
            Permission.ENTERPRISE_UPDATE,
            Permission.ENTERPRISE_ARCHIVE,
            Permission.ENTERPRISE_ASSIGN,
            Permission.FINANCIAL_READ,
            Permission.FINANCIAL_WRITE,
            Permission.FINANCIAL_CORRECT,
            Permission.FINANCIAL_IMPORT,
            Permission.FORECAST_READ,
            Permission.FORECAST_RUN,
            Permission.RISK_READ,
            Permission.REPORT_READ,
            Permission.REPORT_EXPORT,
            Permission.AUDIT_READ,
        }
    ),
    Role.FIELD_OFFICER: frozenset(
        {
            Permission.ENTERPRISE_CREATE,
            Permission.ENTERPRISE_READ,
            Permission.ENTERPRISE_UPDATE,
            Permission.FINANCIAL_READ,
            Permission.FINANCIAL_WRITE,
            Permission.FINANCIAL_IMPORT,
            Permission.FORECAST_READ,
            Permission.RISK_READ,
            Permission.REPORT_READ,
        }
    ),
    Role.ANALYST: frozenset(
        {
            Permission.ENTERPRISE_READ,
            Permission.FINANCIAL_READ,
            Permission.FORECAST_READ,
            Permission.FORECAST_RUN,
            Permission.RISK_READ,
            Permission.RISK_CONFIGURE,
            Permission.REPORT_READ,
            Permission.REPORT_EXPORT,
        }
    ),
    Role.ENTERPRISE_USER: frozenset(
        {
            Permission.ENTERPRISE_READ,
            Permission.FINANCIAL_READ,
            Permission.FINANCIAL_WRITE,
            Permission.FORECAST_READ,
            Permission.RISK_READ,
            Permission.REPORT_READ,
        }
    ),
    Role.READ_ONLY_AUDITOR: frozenset(
        {
            Permission.ENTERPRISE_READ,
            Permission.FINANCIAL_READ,
            Permission.FORECAST_READ,
            Permission.RISK_READ,
            Permission.REPORT_READ,
            Permission.AUDIT_READ,
        }
    ),
}


def permissions_for_roles(roles: Iterable[Role]) -> frozenset[Permission]:
    """Compute the union of permissions granted by ``roles``."""
    granted: set[Permission] = set()
    for role in roles:
        granted.update(ROLE_PERMISSIONS.get(role, frozenset()))
    return frozenset(granted)


def has_permission(roles: Iterable[Role], permission: Permission) -> bool:
    """Return True if any role in ``roles`` grants ``permission``."""
    return permission in permissions_for_roles(roles)


class AuthError(Exception):
    """Base exception for authentication and authorization failures."""


class AuthenticationError(AuthError):
    """Raised when credentials, tokens, or MFA verification fail."""


class AuthorizationError(AuthError):
    """Raised when an authenticated actor lacks required permission."""


class AccountThrottledError(AuthError):
    """Raised when progressive throttling temporarily delays sign-in."""

    def __init__(self, retry_after_seconds: int, message: str = "") -> None:
        self.retry_after_seconds = retry_after_seconds
        super().__init__(
            message or f"Too many failed attempts. Retry after {retry_after_seconds} seconds."
        )


class SessionExpiredError(AuthenticationError):
    """Raised when a session or refresh token has expired or been revoked."""


class DeviceRevokedError(AuthenticationError):
    """Raised when an operation attempts to use a revoked or untrusted device."""


@dataclass(frozen=True)
class User:
    """Local or cloud-capable user account entity."""

    id: str
    username: str
    display_name: str
    password_hash: str
    created_at: str
    updated_at: str
    email: str = ""
    roles: frozenset[Role] = field(default_factory=frozenset)
    is_active: bool = True
    mfa_enabled: bool = False
    mfa_secret_ref: str = ""


@dataclass(frozen=True)
class Device:
    """Registered client installation with an asymmetric public key."""

    id: str
    name: str
    public_key_pem: str
    created_at: str
    last_seen_at: str
    key_algorithm: str = "Ed25519"
    is_trusted: bool = True
    revoked_at: str | None = None

    @property
    def is_active(self) -> bool:
        """Return True if the device is trusted and has not been revoked."""
        return self.is_trusted and self.revoked_at is None


@dataclass(frozen=True)
class Session:
    """Short-lived authenticated session storing only hashed tokens."""

    id: str
    user_id: str
    device_id: str
    token_hash: str
    refresh_token_hash: str
    expires_at: str
    refresh_expires_at: str
    created_at: str
    revoked_at: str | None = None


@dataclass(frozen=True)
class AuthenticatedContext:
    """Verified actor context passed into application services."""

    session_id: str
    user_id: str
    username: str
    display_name: str
    device_id: str
    roles: frozenset[Role]
    permissions: frozenset[Permission]


@dataclass(frozen=True)
class AuthResult:
    """Issued token pair returned once upon authentication or refresh."""

    context: AuthenticatedContext
    access_token: str
    refresh_token: str
    expires_at: str
    refresh_expires_at: str


__all__ = [
    "ROLE_PERMISSIONS",
    "AccountThrottledError",
    "AuthError",
    "AuthResult",
    "AuthenticatedContext",
    "AuthenticationError",
    "AuthorizationError",
    "Device",
    "DeviceRevokedError",
    "Permission",
    "Role",
    "Session",
    "SessionExpiredError",
    "User",
    "has_permission",
    "permissions_for_roles",
]
