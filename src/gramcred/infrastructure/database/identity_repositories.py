"""SQLite adapters for Stage 4 identity, device, session, and throttling ports."""

from __future__ import annotations

from typing import TYPE_CHECKING

from gramcred.domain.entities.identity import Device, Role, Session, User
from gramcred.domain.ports.identity import (
    DeviceRepository,
    LoginAttemptTracker,
    SessionRepository,
    UserRepository,
)
from gramcred.infrastructure.database.engine import connection_read, transaction
from gramcred.infrastructure.database.repositories import SqliteRepository

if TYPE_CHECKING:
    import sqlite3


class SqliteUserRepository(SqliteRepository, UserRepository):
    """SQLite persistence for users and their assigned roles."""

    def create(self, user: User) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO users (
                    id, username, display_name, email, password_hash,
                    is_active, mfa_enabled, mfa_secret_ref, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user.id,
                    user.username,
                    user.display_name,
                    user.email,
                    user.password_hash,
                    1 if user.is_active else 0,
                    1 if user.mfa_enabled else 0,
                    user.mfa_secret_ref,
                    user.created_at,
                    user.updated_at,
                ),
            )
            for role in user.roles:
                self._conn.execute(
                    """
                    INSERT INTO user_roles (user_id, role, assigned_at)
                    VALUES (?, ?, ?)
                    """,
                    (user.id, role.value, user.created_at),
                )

    def get_by_id(self, user_id: str) -> User | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, username, display_name, email, password_hash,
                       is_active, mfa_enabled, mfa_secret_ref, created_at, updated_at
                FROM users
                WHERE id = ?
                """,
                (user_id,),
            ).fetchone()
            if row is None:
                return None
            return self._build_user(row)

    def get_by_username(self, username: str) -> User | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, username, display_name, email, password_hash,
                       is_active, mfa_enabled, mfa_secret_ref, created_at, updated_at
                FROM users
                WHERE username = ? COLLATE NOCASE
                """,
                (username,),
            ).fetchone()
            if row is None:
                return None
            return self._build_user(row)

    def update_password_hash(self, user_id: str, password_hash: str, updated_at: str) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                UPDATE users
                SET password_hash = ?, updated_at = ?
                WHERE id = ?
                """,
                (password_hash, updated_at, user_id),
            )

    def set_roles(self, user_id: str, roles: frozenset[Role], assigned_at: str) -> None:
        with transaction(self._conn):
            self._conn.execute("DELETE FROM user_roles WHERE user_id = ?", (user_id,))
            for role in roles:
                self._conn.execute(
                    """
                    INSERT INTO user_roles (user_id, role, assigned_at)
                    VALUES (?, ?, ?)
                    """,
                    (user_id, role.value, assigned_at),
                )
            self._conn.execute(
                "UPDATE users SET updated_at = ? WHERE id = ?",
                (assigned_at, user_id),
            )

    def count_users(self) -> int:
        with connection_read(self._conn):
            row = self._conn.execute("SELECT COUNT(*) FROM users").fetchone()
        return int(row[0]) if row is not None else 0

    def list_users(self, *, limit: int = 100, offset: int = 0) -> list[User]:
        bounded_limit = max(1, min(int(limit), 500))
        bounded_offset = max(0, int(offset))
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, username, display_name, email, password_hash,
                       is_active, mfa_enabled, mfa_secret_ref, created_at, updated_at
                FROM users
                ORDER BY username ASC
                LIMIT ? OFFSET ?
                """,
                (bounded_limit, bounded_offset),
            ).fetchall()
            return [self._build_user(row) for row in rows]

    def _build_user(self, row: sqlite3.Row) -> User:
        user_id = str(row["id"])
        with connection_read(self._conn):
            role_rows = self._conn.execute(
                "SELECT role FROM user_roles WHERE user_id = ?",
                (user_id,),
            ).fetchall()
        roles = frozenset(Role(str(r["role"])) for r in role_rows)
        return User(
            id=user_id,
            username=str(row["username"]),
            display_name=str(row["display_name"]),
            email=str(row["email"]),
            password_hash=str(row["password_hash"]),
            roles=roles,
            is_active=bool(row["is_active"]),
            mfa_enabled=bool(row["mfa_enabled"]),
            mfa_secret_ref=str(row["mfa_secret_ref"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )


class SqliteDeviceRepository(SqliteRepository, DeviceRepository):
    """SQLite persistence for registered trusted client devices."""

    def register(self, device: Device) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO devices (
                    id, name, public_key_pem, key_algorithm,
                    is_trusted, revoked_at, last_seen_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    device.id,
                    device.name,
                    device.public_key_pem,
                    device.key_algorithm,
                    1 if device.is_trusted else 0,
                    device.revoked_at,
                    device.last_seen_at,
                    device.created_at,
                ),
            )

    def get_by_id(self, device_id: str) -> Device | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, name, public_key_pem, key_algorithm,
                       is_trusted, revoked_at, last_seen_at, created_at
                FROM devices
                WHERE id = ?
                """,
                (device_id,),
            ).fetchone()
        return self._row_to_device(row) if row is not None else None

    def list_devices(self) -> list[Device]:
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT id, name, public_key_pem, key_algorithm,
                       is_trusted, revoked_at, last_seen_at, created_at
                FROM devices
                ORDER BY created_at DESC, id DESC
                """
            ).fetchall()
        return [self._row_to_device(row) for row in rows]

    def revoke(self, device_id: str, revoked_at: str) -> bool:
        with transaction(self._conn):
            cursor = self._conn.execute(
                """
                UPDATE devices
                SET is_trusted = 0, revoked_at = ?
                WHERE id = ? AND revoked_at IS NULL
                """,
                (revoked_at, device_id),
            )
            return cursor.rowcount > 0

    def touch_last_seen(self, device_id: str, seen_at: str) -> None:
        with transaction(self._conn):
            self._conn.execute(
                "UPDATE devices SET last_seen_at = ? WHERE id = ?",
                (seen_at, device_id),
            )

    @staticmethod
    def _row_to_device(row: sqlite3.Row) -> Device:
        return Device(
            id=str(row["id"]),
            name=str(row["name"]),
            public_key_pem=str(row["public_key_pem"]),
            key_algorithm=str(row["key_algorithm"]),
            is_trusted=bool(row["is_trusted"]),
            revoked_at=str(row["revoked_at"]) if row["revoked_at"] is not None else None,
            last_seen_at=str(row["last_seen_at"]),
            created_at=str(row["created_at"]),
        )


class SqliteSessionRepository(SqliteRepository, SessionRepository):
    """SQLite persistence for short-lived hashed opaque sessions."""

    def create(self, session: Session) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO sessions (
                    id, user_id, device_id, token_hash, refresh_token_hash,
                    expires_at, refresh_expires_at, revoked_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session.id,
                    session.user_id,
                    session.device_id,
                    session.token_hash,
                    session.refresh_token_hash,
                    session.expires_at,
                    session.refresh_expires_at,
                    session.revoked_at,
                    session.created_at,
                ),
            )

    def get_by_token_hash(self, token_hash: str) -> Session | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, user_id, device_id, token_hash, refresh_token_hash,
                       expires_at, refresh_expires_at, revoked_at, created_at
                FROM sessions
                WHERE token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
        return self._row_to_session(row) if row is not None else None

    def get_by_refresh_hash(self, refresh_token_hash: str) -> Session | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, user_id, device_id, token_hash, refresh_token_hash,
                       expires_at, refresh_expires_at, revoked_at, created_at
                FROM sessions
                WHERE refresh_token_hash = ?
                """,
                (refresh_token_hash,),
            ).fetchone()
        return self._row_to_session(row) if row is not None else None

    def rotate(
        self,
        session_id: str,
        *,
        new_token_hash: str,
        new_refresh_token_hash: str,
        expires_at: str,
        refresh_expires_at: str,
    ) -> bool:
        with transaction(self._conn):
            cursor = self._conn.execute(
                """
                UPDATE sessions
                SET token_hash = ?,
                    refresh_token_hash = ?,
                    expires_at = ?,
                    refresh_expires_at = ?
                WHERE id = ? AND revoked_at IS NULL
                """,
                (
                    new_token_hash,
                    new_refresh_token_hash,
                    expires_at,
                    refresh_expires_at,
                    session_id,
                ),
            )
            return cursor.rowcount > 0

    def revoke(self, session_id: str, revoked_at: str) -> bool:
        with transaction(self._conn):
            cursor = self._conn.execute(
                """
                UPDATE sessions
                SET revoked_at = ?
                WHERE id = ? AND revoked_at IS NULL
                """,
                (revoked_at, session_id),
            )
            return cursor.rowcount > 0

    def revoke_all_for_user(self, user_id: str, revoked_at: str) -> int:
        with transaction(self._conn):
            cursor = self._conn.execute(
                """
                UPDATE sessions
                SET revoked_at = ?
                WHERE user_id = ? AND revoked_at IS NULL
                """,
                (revoked_at, user_id),
            )
            return cursor.rowcount

    def revoke_all_for_device(self, device_id: str, revoked_at: str) -> int:
        with transaction(self._conn):
            cursor = self._conn.execute(
                """
                UPDATE sessions
                SET revoked_at = ?
                WHERE device_id = ? AND revoked_at IS NULL
                """,
                (revoked_at, device_id),
            )
            return cursor.rowcount

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> Session:
        return Session(
            id=str(row["id"]),
            user_id=str(row["user_id"]),
            device_id=str(row["device_id"]),
            token_hash=str(row["token_hash"]),
            refresh_token_hash=str(row["refresh_token_hash"]),
            expires_at=str(row["expires_at"]),
            refresh_expires_at=str(row["refresh_expires_at"]),
            revoked_at=str(row["revoked_at"]) if row["revoked_at"] is not None else None,
            created_at=str(row["created_at"]),
        )


class SqliteLoginAttemptTracker(SqliteRepository, LoginAttemptTracker):
    """SQLite persistence for per-account and per-device login throttling."""

    def record_attempt(
        self,
        *,
        attempt_id: str,
        username: str,
        device_id: str,
        succeeded: bool,
        attempted_at: str,
    ) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO login_attempts (id, username, device_id, succeeded, attempted_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (attempt_id, username, device_id, 1 if succeeded else 0, attempted_at),
            )

    def recent_failures(self, username: str, since_iso: str) -> int:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT COUNT(*) FROM login_attempts
                WHERE username = ? COLLATE NOCASE
                  AND succeeded = 0
                  AND attempted_at >= ?
                """,
                (username, since_iso),
            ).fetchone()
        return int(row[0]) if row is not None else 0

    def recent_device_failures(self, device_id: str, since_iso: str) -> int:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT COUNT(*) FROM login_attempts
                WHERE device_id = ?
                  AND succeeded = 0
                  AND attempted_at >= ?
                """,
                (device_id, since_iso),
            ).fetchone()
        return int(row[0]) if row is not None else 0

    def latest_failure_at(self, username: str) -> str | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT attempted_at FROM login_attempts
                WHERE username = ? COLLATE NOCASE
                  AND succeeded = 0
                ORDER BY attempted_at DESC
                LIMIT 1
                """,
                (username,),
            ).fetchone()
        return str(row["attempted_at"]) if row is not None else None

    def latest_device_failure_at(self, device_id: str) -> str | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT attempted_at FROM login_attempts
                WHERE device_id = ?
                  AND succeeded = 0
                ORDER BY attempted_at DESC
                LIMIT 1
                """,
                (device_id,),
            ).fetchone()
        return str(row["attempted_at"]) if row is not None else None
