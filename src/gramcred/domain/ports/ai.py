"""Domain ports for modular AI providers and conversation persistence."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from gramcred.domain.entities.ai import (
        AiContextBundle,
        AiConversation,
        AiMessage,
        AiProviderInfo,
        AiResponse,
    )


class AiProvider(ABC):
    """Port implemented by local, rule-based, or future cloud AI providers."""

    @abstractmethod
    def info(self) -> AiProviderInfo:
        """Return honest runtime metadata and availability status."""
        ...

    @abstractmethod
    def generate(
        self,
        prompt: str,
        context: AiContextBundle,
        history: Sequence[AiMessage],
        *,
        external_consent_granted: bool = False,
    ) -> AiResponse:
        """Generate an advisory response strictly from ``prompt`` and ``context``."""
        ...


class AiConversationRepository(ABC):
    """Persistence port for user- and enterprise-isolated AI conversations."""

    @abstractmethod
    def create_conversation(self, conversation: AiConversation) -> None:
        """Persist a new conversation header."""
        ...

    @abstractmethod
    def get_conversation(
        self,
        conversation_id: str,
        *,
        user_id: str,
    ) -> AiConversation | None:
        """Return a conversation owned by ``user_id``, or None."""
        ...

    @abstractmethod
    def list_conversations(
        self,
        *,
        user_id: str,
        enterprise_id: str | None = None,
        filter_by_enterprise: bool = False,
        limit: int = 50,
    ) -> list[AiConversation]:
        """List conversations owned by ``user_id`` ordered by most recent update."""
        ...

    @abstractmethod
    def touch_conversation(self, conversation_id: str, updated_at: str) -> None:
        """Update conversation ``updated_at`` timestamp."""
        ...

    @abstractmethod
    def append_message(self, message: AiMessage) -> None:
        """Append a single message to a conversation."""
        ...

    @abstractmethod
    def list_messages(
        self,
        conversation_id: str,
        *,
        user_id: str,
        limit: int = 200,
    ) -> list[AiMessage]:
        """Return ordered messages for a conversation owned by ``user_id``."""
        ...

    @abstractmethod
    def clear_messages(self, conversation_id: str, *, user_id: str) -> int:
        """Delete messages inside a conversation owned by ``user_id``."""
        ...


__all__ = [
    "AiConversationRepository",
    "AiProvider",
]
