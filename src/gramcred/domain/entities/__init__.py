"""Domain entities package."""

from gramcred.domain.entities.identity import (
    ROLE_PERMISSIONS,
    AccountThrottledError,
    AuthenticatedContext,
    AuthenticationError,
    AuthError,
    AuthorizationError,
    AuthResult,
    Device,
    DeviceRevokedError,
    Permission,
    Role,
    Session,
    SessionExpiredError,
    User,
    has_permission,
    permissions_for_roles,
)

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
