"""Application service for GramCred's modular, RBAC-gated AI Assistant.

Security & privacy guarantees:
- Context assembly verifies RBAC permissions before reading any enterprise,
  financial, forecast, risk, or report records.
- Strict enterprise isolation: enterprise-scoped requests and conversations
  never read or mix data from a different enterprise.
- External consent gate: cloud providers cannot run unless
  ``external_consent_granted=True`` is passed explicitly.
- Zero sensitive logging: prompt text, responses, financial amounts, keys, and
  passwords are never emitted to application logs or audit metadata.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import structlog

from gramcred.domain.entities.ai import (
    AiContextBundle,
    AiContextScope,
    AiConversation,
    AiError,
    AiMessage,
    AiMessageRole,
    AiProviderInfo,
    CloudAiConsentRequiredError,
)
from gramcred.domain.entities.identity import AuthorizationError, Permission
from gramcred.domain.value_objects import new_id, utc_now_iso
from gramcred.infrastructure.database.engine import connection_read

if TYPE_CHECKING:
    import sqlite3

    from gramcred.application.enterprise_service import EnterpriseService
    from gramcred.application.financial_service import FinancialService
    from gramcred.application.forecasting_service import ForecastingService
    from gramcred.application.knowledge_service import KnowledgeService
    from gramcred.application.risk_service import RiskService
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.domain.ports import AuditLogger
    from gramcred.domain.ports.ai import AiConversationRepository
    from gramcred.infrastructure.ai.providers import AiProviderRegistry

logger = structlog.get_logger("gramcred.ai")

_MAX_TITLE_LEN = 64


class AiAssistantService:
    """Coordinates authorized context assembly, AI provider calls, and chat history."""

    def __init__(
        self,
        *,
        conn: sqlite3.Connection,
        provider_registry: AiProviderRegistry,
        conversation_repo: AiConversationRepository,
        knowledge_service: KnowledgeService,
        enterprise_service: EnterpriseService,
        financial_service: FinancialService,
        forecasting_service: ForecastingService,
        risk_service: RiskService,
        audit_logger: AuditLogger,
    ) -> None:
        self._conn = conn
        self._registry = provider_registry
        self._conversation_repo = conversation_repo
        self._knowledge_service = knowledge_service
        self._enterprise_service = enterprise_service
        self._financial_service = financial_service
        self._forecasting_service = forecasting_service
        self._risk_service = risk_service
        self._audit_logger = audit_logger
        self._active_provider_id = provider_registry.default_provider_id

    def list_providers(self) -> list[AiProviderInfo]:
        """Return metadata for all registered AI providers."""
        return self._registry.list_infos()

    def get_active_provider_info(self) -> AiProviderInfo:
        """Return status metadata for the currently selected provider."""
        return self._registry.get(self._active_provider_id).info()

    def set_active_provider(self, provider_id: str) -> AiProviderInfo:
        """Select the active provider by ID and return its metadata."""
        info = self._registry.get(provider_id).info()
        self._active_provider_id = info.provider_id
        logger.info("ai.provider_selected", provider_id=info.provider_id, kind=info.kind.value)
        return info

    def list_conversations(
        self,
        actor: AuthenticatedContext,
        *,
        enterprise_id: str | None = None,
        filter_by_enterprise: bool = False,
        limit: int = 50,
    ) -> list[AiConversation]:
        """List conversation history scoped strictly to ``actor.user_id``."""
        return self._conversation_repo.list_conversations(
            user_id=actor.user_id,
            enterprise_id=enterprise_id,
            filter_by_enterprise=filter_by_enterprise,
            limit=limit,
        )

    def get_messages(
        self,
        actor: AuthenticatedContext,
        conversation_id: str,
        *,
        enterprise_id: str | None = None,
    ) -> list[AiMessage]:
        """Return messages for a conversation owned by ``actor`` and matching enterprise."""
        conv = self._require_conversation(actor, conversation_id, enterprise_id=enterprise_id)
        return self._conversation_repo.list_messages(conv.id, user_id=actor.user_id)

    def clear_conversation(
        self,
        actor: AuthenticatedContext,
        conversation_id: str,
        *,
        enterprise_id: str | None = None,
    ) -> int:
        """Clear messages from a conversation owned by ``actor``."""
        conv = self._require_conversation(actor, conversation_id, enterprise_id=enterprise_id)
        removed = self._conversation_repo.clear_messages(conv.id, user_id=actor.user_id)
        self._conversation_repo.touch_conversation(conv.id, utc_now_iso())
        self._audit_logger.record(
            event_type="ai.conversation_cleared",
            actor=f"user:{actor.user_id}",
            entity_type="ai_conversation",
            entity_id=conv.id,
            summary="Cleared AI Assistant conversation history",
            metadata={"removed_count": removed},
        )
        logger.info("ai.conversation_cleared", conversation_id=conv.id, removed_count=removed)
        return removed

    def create_conversation(
        self,
        actor: AuthenticatedContext,
        *,
        title: str = "New Conversation",
        enterprise_id: str | None = None,
        context_scope: AiContextScope = AiContextScope.GENERAL,
    ) -> AiConversation:
        """Create an empty conversation scoped to ``actor`` and optional enterprise."""
        clean_ent = enterprise_id.strip() if enterprise_id else None
        if clean_ent is not None:
            self._require_permission(actor, Permission.ENTERPRISE_READ)
            self._enterprise_service.get_enterprise(actor, clean_ent)
        now = utc_now_iso()
        conv = AiConversation(
            id=new_id(),
            user_id=actor.user_id,
            enterprise_id=clean_ent,
            title=title.strip()[:_MAX_TITLE_LEN] or "New Conversation",
            context_scope=context_scope,
            created_at=now,
            updated_at=now,
        )
        self._conversation_repo.create_conversation(conv)
        return conv

    def send_message(
        self,
        actor: AuthenticatedContext,
        prompt: str,
        *,
        conversation_id: str | None = None,
        enterprise_id: str | None = None,
        context_scope: AiContextScope = AiContextScope.GENERAL,
        provider_id: str | None = None,
        external_consent_granted: bool = False,
    ) -> tuple[AiConversation, AiMessage, AiMessage]:
        """Authorize context, persist prompt & response, and return ``(conv, user_msg, reply)``.

        Raises ``AuthorizationError`` when ``actor`` lacks permission for the
        requested ``context_scope``, ``CloudAiConsentRequiredError`` if an external
        provider is invoked without explicit consent, and ``AiProviderUnavailableError``
        if the selected model runtime is not configured.
        """
        clean_prompt = prompt.strip()
        if not clean_prompt:
            raise ValueError("Please enter a question before sending.")

        scope = (
            context_scope
            if isinstance(context_scope, AiContextScope)
            else AiContextScope(str(context_scope))
        )
        clean_ent = enterprise_id.strip() if enterprise_id else None
        provider = self._registry.get(provider_id or self._active_provider_id)
        pinfo = provider.info()

        # Check RBAC and build strictly authorized, enterprise-isolated context first.
        context = self._build_context(actor, scope, clean_ent, clean_prompt)

        # Ensure conversation belongs to actor and matches enterprise isolation.
        if conversation_id is not None:
            conv = self._require_conversation(actor, conversation_id, enterprise_id=clean_ent)
        else:
            title = clean_prompt[:_MAX_TITLE_LEN]
            conv = self.create_conversation(
                actor,
                title=title,
                enterprise_id=clean_ent,
                context_scope=scope,
            )

        history = self._conversation_repo.list_messages(conv.id, user_id=actor.user_id, limit=20)
        now = utc_now_iso()
        user_msg = AiMessage(
            id=new_id(),
            conversation_id=conv.id,
            enterprise_id=conv.enterprise_id,
            role=AiMessageRole.USER,
            content=clean_prompt,
            context_scope=scope,
            created_at=now,
        )
        self._conversation_repo.append_message(user_msg)

        # Enforce external consent gate BEFORE invoking any provider that may transmit data.
        if pinfo.requires_consent and not external_consent_granted:
            err_msg = (
                "External AI consent required: GramCred will never send financial or "
                "enterprise data to a cloud AI provider without your explicit approval."
            )
            self._persist_error_message(
                conv,
                scope,
                pinfo.display_name,
                pinfo.model_version,
                err_msg,
                "consent_required",
            )
            self._audit_logger.record(
                event_type="ai.consent_blocked",
                actor=f"user:{actor.user_id}",
                entity_type="ai_provider",
                entity_id=pinfo.provider_id,
                summary="Blocked external AI request lacking explicit user consent",
                metadata={"scope": scope.value},
            )
            logger.info(
                "ai.consent_blocked",
                provider_id=pinfo.provider_id,
                scope=scope.value,
                conversation_id=conv.id,
            )
            raise CloudAiConsentRequiredError(err_msg)

        try:
            response = provider.generate(
                clean_prompt,
                context,
                history,
                external_consent_granted=external_consent_granted,
            )
        except AiError as exc:
            self._persist_error_message(
                conv,
                scope,
                pinfo.display_name,
                pinfo.model_version,
                str(exc),
                type(exc).__name__,
            )
            logger.info(
                "ai.provider_error",
                provider_id=pinfo.provider_id,
                scope=scope.value,
                error_type=type(exc).__name__,
            )
            raise
        except Exception as exc:
            safe_message = (
                "The AI provider encountered an internal error while generating a response. "
                "No financial data was modified."
            )
            self._persist_error_message(
                conv,
                scope,
                pinfo.display_name,
                pinfo.model_version,
                safe_message,
                "provider_exception",
            )
            logger.error(
                "ai.provider_exception",
                provider_id=pinfo.provider_id,
                scope=scope.value,
                error_type=type(exc).__name__,
            )
            raise AiError(safe_message) from exc

        reply_now = utc_now_iso()
        assistant_msg = AiMessage(
            id=new_id(),
            conversation_id=conv.id,
            enterprise_id=conv.enterprise_id,
            role=AiMessageRole.ASSISTANT,
            content=response.content,
            context_scope=response.used_context_scope,
            provider_name=response.provider_name,
            model_version=response.model_version,
            is_advisory=response.is_advisory,
            created_at=reply_now,
        )
        self._conversation_repo.append_message(assistant_msg)
        self._conversation_repo.touch_conversation(conv.id, reply_now)
        self._audit_logger.record(
            event_type="ai.query_answered",
            actor=f"user:{actor.user_id}",
            entity_type="ai_conversation",
            entity_id=conv.id,
            summary=f"AI Assistant answered query in scope '{scope.value}'",
            metadata={
                "provider_id": response.provider_id,
                "model_version": response.model_version,
                "scope": scope.value,
                "enterprise_scoped": conv.enterprise_id is not None,
            },
        )
        # Never log prompt text, response text, or financial amounts.
        logger.info(
            "ai.query_answered",
            conversation_id=conv.id,
            provider_id=response.provider_id,
            scope=scope.value,
        )
        return conv, user_msg, assistant_msg

    def _persist_error_message(
        self,
        conv: AiConversation,
        scope: AiContextScope,
        provider_name: str,
        model_version: str,
        content: str,
        error_code: str,
    ) -> AiMessage:
        now = utc_now_iso()
        msg = AiMessage(
            id=new_id(),
            conversation_id=conv.id,
            enterprise_id=conv.enterprise_id,
            role=AiMessageRole.ERROR,
            content=content,
            context_scope=scope,
            provider_name=provider_name,
            model_version=model_version,
            is_advisory=False,
            error_code=error_code,
            created_at=now,
        )
        self._conversation_repo.append_message(msg)
        self._conversation_repo.touch_conversation(conv.id, now)
        return msg

    def _require_conversation(
        self,
        actor: AuthenticatedContext,
        conversation_id: str,
        *,
        enterprise_id: str | None,
    ) -> AiConversation:
        conv = self._conversation_repo.get_conversation(conversation_id, user_id=actor.user_id)
        if conv is None:
            raise ValueError(f"Conversation not found: {conversation_id}")
        if conv.enterprise_id != enterprise_id:
            raise ValueError("Conversation belongs to a different enterprise context.")
        return conv

    def _build_context(
        self,
        actor: AuthenticatedContext,
        scope: AiContextScope,
        enterprise_id: str | None,
        prompt: str,
    ) -> AiContextBundle:
        if scope == AiContextScope.GENERAL:
            articles = self._knowledge_service.search_articles(prompt)[:3]
            return AiContextBundle(
                scope=scope,
                enterprise_id=enterprise_id,
                knowledge_snippets=tuple((a.title, a.summary) for a in articles),
            )

        if scope == AiContextScope.ENTERPRISE:
            self._require_permission(actor, Permission.ENTERPRISE_READ)
            if enterprise_id is None:
                enterprises = self._enterprise_service.list_enterprises(actor, limit=500)
                return AiContextBundle(
                    scope=scope,
                    facts={"has_enterprise": False, "enterprise_count": len(enterprises)},
                )
            ent = self._enterprise_service.get_enterprise(actor, enterprise_id)
            loc = ", ".join(p for p in (ent.village, ent.district, ent.state, ent.country) if p)
            return AiContextBundle(
                scope=scope,
                enterprise_id=ent.id,
                enterprise_name=ent.name,
                facts={
                    "has_enterprise": True,
                    "name": ent.name,
                    "code": ent.code,
                    "status": ent.status.value,
                    "version": ent.version,
                    "sector": ent.sector,
                    "location": loc,
                    "owner_name": ent.owner_name,
                    "updated_at": ent.updated_at,
                },
            )

        if scope == AiContextScope.FINANCIAL_SUMMARY:
            self._require_permission(actor, Permission.FINANCIAL_READ)
            if enterprise_id is None:
                return AiContextBundle(scope=scope, facts={"has_enterprise": False})
            self._require_permission(actor, Permission.ENTERPRISE_READ)
            ent = self._enterprise_service.get_enterprise(actor, enterprise_id)
            summary = self._financial_service.get_summary(actor, ent.id)
            return AiContextBundle(
                scope=scope,
                enterprise_id=ent.id,
                enterprise_name=ent.name,
                facts={
                    "has_enterprise": True,
                    "currency": summary.currency,
                    "total_income_minor": summary.total_income_minor,
                    "total_expense_minor": summary.total_expense_minor,
                    "net_cash_flow_minor": summary.net_cash_flow_minor,
                    "total_receivable_minor": summary.total_receivable_minor,
                    "total_payable_minor": summary.total_payable_minor,
                    "total_loan_disbursed_minor": summary.total_loan_disbursed_minor,
                    "total_repayment_minor": summary.total_repayment_minor,
                    "outstanding_loan_minor": summary.outstanding_loan_minor,
                    "transaction_count": summary.transaction_count,
                },
            )

        if scope == AiContextScope.FORECAST:
            self._require_permission(actor, Permission.FORECAST_READ)
            if enterprise_id is None:
                return AiContextBundle(scope=scope, facts={"has_enterprise": False})
            self._require_permission(actor, Permission.ENTERPRISE_READ)
            ent = self._enterprise_service.get_enterprise(actor, enterprise_id)
            runs = self._forecasting_service.list_runs(actor, ent.id, limit=1)
            if not runs:
                return AiContextBundle(
                    scope=scope,
                    enterprise_id=ent.id,
                    enterprise_name=ent.name,
                    facts={"has_enterprise": True, "has_forecast": False},
                )
            run = runs[0]
            metrics_dict: dict[str, Any] | None = None
            if run.metrics is not None:
                metrics_dict = {
                    "mae_minor": run.metrics.mae_minor,
                    "rmse_minor": run.metrics.rmse_minor,
                    "mape_pct": run.metrics.mape_pct,
                    "eval_periods": run.metrics.eval_periods,
                }
            return AiContextBundle(
                scope=scope,
                enterprise_id=ent.id,
                enterprise_name=ent.name,
                facts={
                    "has_enterprise": True,
                    "has_forecast": True,
                    "run_id": run.id,
                    "model_name": run.model_name,
                    "model_version": run.model_version,
                    "horizon_months": run.horizon_months,
                    "dataset_sha256": run.dataset_sha256,
                    "data_quality_note": run.data_quality_note,
                    "created_at": run.created_at,
                    "currency": "INR",
                    "metrics": metrics_dict,
                    "points": [
                        {
                            "period": pt.period,
                            "horizon_step": pt.horizon_step,
                            "point_estimate_minor": pt.point_estimate_minor,
                            "lower_bound_minor": pt.lower_bound_minor,
                            "upper_bound_minor": pt.upper_bound_minor,
                        }
                        for pt in run.points
                    ],
                },
            )

        if scope == AiContextScope.RISK:
            self._require_permission(actor, Permission.RISK_READ)
            if enterprise_id is None:
                return AiContextBundle(scope=scope, facts={"has_enterprise": False})
            self._require_permission(actor, Permission.ENTERPRISE_READ)
            ent = self._enterprise_service.get_enterprise(actor, enterprise_id)
            assessments = self._risk_service.list_assessments(actor, ent.id, limit=1)
            if not assessments:
                return AiContextBundle(
                    scope=scope,
                    enterprise_id=ent.id,
                    enterprise_name=ent.name,
                    facts={"has_enterprise": True, "has_risk": False},
                )
            a = assessments[0]
            return AiContextBundle(
                scope=scope,
                enterprise_id=ent.id,
                enterprise_name=ent.name,
                facts={
                    "has_enterprise": True,
                    "has_risk": True,
                    "assessment_id": a.id,
                    "score": a.score,
                    "level": a.level.value,
                    "engine_name": a.engine_name,
                    "engine_version": a.engine_version,
                    "created_at": a.created_at,
                    "factors": [
                        {
                            "code": f.code,
                            "label": f.label,
                            "points": f.points,
                            "evidence": f.evidence,
                            "source": f.source,
                        }
                        for f in a.factors
                    ],
                    "recommendations": [
                        {
                            "reason": r.reason,
                            "evidence": r.evidence,
                            "confidence": r.confidence,
                            "time_window": r.time_window,
                        }
                        for r in a.recommendations
                    ],
                },
            )

        # AiContextScope.REPORT
        self._require_permission(actor, Permission.REPORT_READ)
        if enterprise_id is not None:
            # Strict enterprise isolation: never leak portfolio-wide totals into
            # an enterprise-scoped conversation.
            self._require_permission(actor, Permission.ENTERPRISE_READ)
            ent = self._enterprise_service.get_enterprise(actor, enterprise_id)
            facts: dict[str, Any] = {
                "mode": "enterprise_snapshot",
                "status": ent.status.value,
                "version": ent.version,
                "sector": ent.sector,
                "currency": "INR",
                "financial_included": False,
            }
            if Permission.FINANCIAL_READ in actor.permissions:
                summary = self._financial_service.get_summary(actor, ent.id)
                facts.update(
                    {
                        "financial_included": True,
                        "currency": summary.currency,
                        "total_income_minor": summary.total_income_minor,
                        "total_expense_minor": summary.total_expense_minor,
                        "net_cash_flow_minor": summary.net_cash_flow_minor,
                        "outstanding_loan_minor": summary.outstanding_loan_minor,
                    }
                )
            if Permission.RISK_READ in actor.permissions:
                risks = self._risk_service.list_assessments(actor, ent.id, limit=1)
                if risks:
                    facts["latest_risk_score"] = risks[0].score
                    facts["latest_risk_level"] = risks[0].level.value
            return AiContextBundle(
                scope=scope,
                enterprise_id=ent.id,
                enterprise_name=ent.name,
                facts=facts,
            )

        # Portfolio-wide report requires explicit portfolio scope (enterprise_id=None).
        with connection_read(self._conn):
            row = self._conn.execute(
                """
                SELECT id, report_type, title, content_sha256, payload_json, created_at
                FROM reports
                ORDER BY created_at DESC
                LIMIT 1
                """
            ).fetchone()
        if row is None:
            return AiContextBundle(scope=scope, facts={"mode": "none"})

        payload = json.loads(str(row["payload_json"]))
        return AiContextBundle(
            scope=scope,
            facts={
                "mode": "portfolio_report",
                "report_id": str(row["id"]),
                "report_type": str(row["report_type"]),
                "title": str(row["title"]),
                "content_sha256": str(row["content_sha256"]),
                "created_at": str(row["created_at"]),
                "currency": payload.get("currency", "INR"),
                "total_enterprises": payload.get("total_enterprises", 0),
                "active_enterprises": payload.get("active_enterprises", 0),
                "archived_enterprises": payload.get("archived_enterprises", 0),
                "total_income_minor": payload.get("total_income_minor", 0),
                "total_expense_minor": payload.get("total_expense_minor", 0),
                "net_cash_flow_minor": payload.get("net_cash_flow_minor", 0),
                "total_outstanding_loan_minor": payload.get("total_outstanding_loan_minor", 0),
                "risk_low_count": payload.get("risk_low_count", 0),
                "risk_medium_count": payload.get("risk_medium_count", 0),
                "risk_high_count": payload.get("risk_high_count", 0),
            },
        )

    def _require_permission(
        self,
        actor: AuthenticatedContext,
        permission: Permission,
    ) -> None:
        if permission not in actor.permissions:
            self._audit_logger.record(
                event_type="auth.access_denied",
                actor=f"user:{actor.user_id}",
                entity_type="permission",
                entity_id=permission.value,
                summary=f"Denied AI context permission '{permission.value}' to '{actor.username}'",
            )
            raise AuthorizationError(f"Missing required permission: {permission.value}")


__all__ = ["AiAssistantService"]
