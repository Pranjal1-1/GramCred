"""SQLite persistence adapter for AI Assistant conversations and messages."""

from __future__ import annotations

from typing import TYPE_CHECKING

from gramcred.domain.entities.ai import (
    AiContextScope,
    AiConversation,
    AiMessage,
    AiMessageRole,
)
from gramcred.domain.ports.ai import AiConversationRepository
from gramcred.infrastructure.database.engine import connection_read, transaction

if TYPE_CHECKING:
    import sqlite3


class SqliteAiConversationRepository(AiConversationRepository):
    """Stores user- and enterprise-isolated AI conversations inside SQLite."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create_conversation(self, conversation: AiConversation) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO ai_conversations (
                    id, user_id, enterprise_id, title, context_scope, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    conversation.id,
                    conversation.user_id,
                    conversation.enterprise_id,
                    conversation.title,
                    conversation.context_scope.value,
                    conversation.created_at,
                    conversation.updated_at,
                ),
            )

    def get_conversation(
        self,
        conversation_id: str,
        *,
        user_id: str,
    ) -> AiConversation | None:
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, user_id, enterprise_id, title, context_scope, created_at, updated_at
                FROM ai_conversations
                WHERE id = ? AND user_id = ?
                """,
                (conversation_id, user_id),
            ).fetchone()
        if row is None:
            return None
        return _row_to_conversation(row)

    def list_conversations(
        self,
        *,
        user_id: str,
        enterprise_id: str | None = None,
        filter_by_enterprise: bool = False,
        limit: int = 50,
    ) -> list[AiConversation]:
        with connection_read(self._conn):
            if filter_by_enterprise:
                if enterprise_id is None:
                    rows = self._conn.execute(
                        """
                        SELECT id, user_id, enterprise_id, title, context_scope, created_at, updated_at
                        FROM ai_conversations
                        WHERE user_id = ? AND enterprise_id IS NULL
                        ORDER BY updated_at DESC
                        LIMIT ?
                        """,
                        (user_id, limit),
                    ).fetchall()
                else:
                    rows = self._conn.execute(
                        """
                        SELECT id, user_id, enterprise_id, title, context_scope, created_at, updated_at
                        FROM ai_conversations
                        WHERE user_id = ? AND enterprise_id = ?
                        ORDER BY updated_at DESC
                        LIMIT ?
                        """,
                        (user_id, enterprise_id, limit),
                    ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT id, user_id, enterprise_id, title, context_scope, created_at, updated_at
                    FROM ai_conversations
                    WHERE user_id = ?
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (user_id, limit),
                ).fetchall()
        return [_row_to_conversation(r) for r in rows]

    def touch_conversation(self, conversation_id: str, updated_at: str) -> None:
        with transaction(self._conn):
            self._conn.execute(
                "UPDATE ai_conversations SET updated_at = ? WHERE id = ?",
                (updated_at, conversation_id),
            )

    def append_message(self, message: AiMessage) -> None:
        with transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO ai_messages (
                    id, conversation_id, enterprise_id, role, content, context_scope,
                    provider_name, model_version, is_advisory, error_code, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.id,
                    message.conversation_id,
                    message.enterprise_id,
                    message.role.value,
                    message.content,
                    message.context_scope.value,
                    message.provider_name,
                    message.model_version,
                    1 if message.is_advisory else 0,
                    message.error_code,
                    message.created_at,
                ),
            )

    def list_messages(
        self,
        conversation_id: str,
        *,
        user_id: str,
        limit: int = 200,
    ) -> list[AiMessage]:
        with connection_read(self._conn):
            rows = self._conn.execute(
                """
                SELECT m.id, m.conversation_id, m.enterprise_id, m.role, m.content,
                       m.context_scope, m.provider_name, m.model_version, m.is_advisory,
                       m.error_code, m.created_at
                FROM ai_messages m
                INNER JOIN ai_conversations c ON c.id = m.conversation_id
                WHERE m.conversation_id = ? AND c.user_id = ?
                ORDER BY m.created_at ASC, m.rowid ASC
                LIMIT ?
                """,
                (conversation_id, user_id, limit),
            ).fetchall()
        return [_row_to_message(r) for r in rows]

    def clear_messages(self, conversation_id: str, *, user_id: str) -> int:
        with transaction(self._conn):
            cur = self._conn.execute(
                """
                DELETE FROM ai_messages
                WHERE conversation_id = ?
                  AND EXISTS (
                      SELECT 1 FROM ai_conversations c
                      WHERE c.id = ai_messages.conversation_id AND c.user_id = ?
                  )
                """,
                (conversation_id, user_id),
            )
            return int(cur.rowcount)


def _row_to_conversation(row: sqlite3.Row) -> AiConversation:
    return AiConversation(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        enterprise_id=str(row["enterprise_id"]) if row["enterprise_id"] is not None else None,
        title=str(row["title"]),
        context_scope=AiContextScope(str(row["context_scope"])),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _row_to_message(row: sqlite3.Row) -> AiMessage:
    return AiMessage(
        id=str(row["id"]),
        conversation_id=str(row["conversation_id"]),
        enterprise_id=str(row["enterprise_id"]) if row["enterprise_id"] is not None else None,
        role=AiMessageRole(str(row["role"])),
        content=str(row["content"]),
        context_scope=AiContextScope(str(row["context_scope"])),
        provider_name=str(row["provider_name"]),
        model_version=str(row["model_version"]),
        is_advisory=bool(row["is_advisory"]),
        error_code=str(row["error_code"]),
        created_at=str(row["created_at"]),
    )


__all__ = ["SqliteAiConversationRepository"]
