"""AI Assistant domain entities, scopes, provider metadata, and errors.

No framework dependencies. Supports modular local, rule-based offline, and
future consent-gated cloud AI providers while keeping recommendations advisory
and honest about model availability.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

ADVISORY_DISCLAIMER = (
    "Advisory decision support only — automated explanations do not constitute "
    "credit approval or financial advice and require human review."
)


class AiContextScope(StrEnum):
    """Authorized GramCred data scope passed to the AI Assistant."""

    GENERAL = "general"
    ENTERPRISE = "enterprise"
    FINANCIAL_SUMMARY = "financial_summary"
    FORECAST = "forecast"
    RISK = "risk"
    REPORT = "report"


CONTEXT_SCOPE_LABELS: dict[AiContextScope, str] = {
    AiContextScope.GENERAL: "General Help & Knowledge",
    AiContextScope.ENTERPRISE: "Enterprise Profile",
    AiContextScope.FINANCIAL_SUMMARY: "Financial Summary",
    AiContextScope.FORECAST: "Cash-Flow Forecast",
    AiContextScope.RISK: "Risk Assessment",
    AiContextScope.REPORT: "Report Interpretation",
}


class AiProviderKind(StrEnum):
    """Category of AI backend provider."""

    LOCAL_RULE_BASED = "local_rule_based"
    LOCAL_MODEL = "local_model"
    CLOUD_API = "cloud_api"
    UNCONFIGURED = "unconfigured"


class AiProviderStatus(StrEnum):
    """Runtime availability status reported honestly to the user."""

    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    REQUIRES_CONSENT = "requires_consent"


class AiMessageRole(StrEnum):
    """Message author role inside a conversation thread."""

    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    ERROR = "error"


class AiError(Exception):
    """Base error for AI Assistant operations."""


class AiProviderUnavailableError(AiError):
    """Raised when no configured/reachable AI model runtime is available."""


class CloudAiConsentRequiredError(AiError):
    """Raised when an external AI provider is invoked without explicit consent."""


@dataclass(frozen=True)
class AiProviderInfo:
    """Descriptor advertised by an ``AiProvider`` implementation."""

    provider_id: str
    display_name: str
    kind: AiProviderKind
    status: AiProviderStatus
    model_version: str
    is_offline: bool
    requires_consent: bool
    description: str


@dataclass(frozen=True)
class AiContextBundle:
    """Authorized, enterprise-isolated context snapshot supplied to a provider."""

    scope: AiContextScope
    enterprise_id: str | None = None
    enterprise_name: str = ""
    facts: dict[str, Any] = field(default_factory=dict)
    knowledge_snippets: tuple[tuple[str, str], ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class AiResponse:
    """Structured response produced by an ``AiProvider``."""

    content: str
    provider_id: str
    provider_name: str
    model_version: str
    kind: AiProviderKind
    used_context_scope: AiContextScope
    is_advisory: bool = True
    disclaimer: str = ADVISORY_DISCLAIMER
    citations: tuple[str, ...] = ()


@dataclass(frozen=True)
class AiConversation:
    """Persisted AI Assistant conversation thread scoped to user and enterprise."""

    id: str
    user_id: str
    enterprise_id: str | None
    title: str
    context_scope: AiContextScope
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class AiMessage:
    """Single message persisted in an AI Assistant conversation."""

    id: str
    conversation_id: str
    role: AiMessageRole
    content: str
    context_scope: AiContextScope
    created_at: str
    enterprise_id: str | None = None
    provider_name: str = ""
    model_version: str = ""
    is_advisory: bool = False
    error_code: str = ""


__all__ = [
    "ADVISORY_DISCLAIMER",
    "CONTEXT_SCOPE_LABELS",
    "AiContextBundle",
    "AiContextScope",
    "AiConversation",
    "AiError",
    "AiMessage",
    "AiMessageRole",
    "AiProviderInfo",
    "AiProviderKind",
    "AiProviderStatus",
    "AiProviderUnavailableError",
    "AiResponse",
    "CloudAiConsentRequiredError",
]
