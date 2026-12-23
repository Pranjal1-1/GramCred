"""Integration tests for the offline Knowledge Center and modular AI Assistant."""

from __future__ import annotations

import socket
from typing import TYPE_CHECKING, Any

import pytest
import structlog

from gramcred.application.ai_service import AiAssistantService
from gramcred.application.analytics_service import AnalyticsService
from gramcred.application.auth_service import AuthService
from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.financial_service import FinancialService
from gramcred.application.forecasting_service import ForecastingService
from gramcred.application.knowledge_service import KnowledgeService
from gramcred.application.pipeline_service import DataPipelineService
from gramcred.application.risk_service import RiskService
from gramcred.domain.entities.ai import (
    AiContextBundle,
    AiContextScope,
    AiError,
    AiMessage,
    AiMessageRole,
    AiProviderInfo,
    AiProviderKind,
    AiProviderStatus,
    AiProviderUnavailableError,
    AiResponse,
    CloudAiConsentRequiredError,
)
from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import (
    AuthenticatedContext,
    AuthorizationError,
    Permission,
    Role,
)
from gramcred.domain.entities.knowledge import KnowledgeCategory
from gramcred.domain.ports.ai import AiProvider
from gramcred.infrastructure.ai import (
    AiProviderRegistry,
    CloudAiProviderStub,
    LocalGroundedExplainerProvider,
    UnconfiguredLocalModelProvider,
    build_default_provider_registry,
)
from gramcred.infrastructure.database.ai_repositories import SqliteAiConversationRepository
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.database.enterprise_repositories import (
    SqliteAssignmentRepository,
    SqliteDocumentRepository,
    SqliteEnterpriseRepository,
)
from gramcred.infrastructure.database.financial_repositories import (
    SqliteFinancialAccountRepository,
    SqliteImportJobRepository,
    SqliteLoanRepository,
    SqliteTransactionRepository,
)
from gramcred.infrastructure.database.forecast_repositories import SqliteForecastRepository
from gramcred.infrastructure.database.identity_repositories import (
    SqliteDeviceRepository,
    SqliteLoginAttemptTracker,
    SqliteSessionRepository,
    SqliteUserRepository,
)
from gramcred.infrastructure.database.pipeline_repositories import (
    SqliteFeatureDatasetRepository,
    SqliteObservationRepository,
)
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.database.risk_repositories import SqliteRiskAssessmentRepository
from gramcred.infrastructure.ml import MovingAverageForecastModel
from gramcred.infrastructure.security import (
    Argon2PasswordHasher,
    DeviceIdentityManager,
    InMemorySecretStore,
)
from gramcred.infrastructure.storage import LocalDocumentBlobStore

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import MutableMapping, Sequence
    from pathlib import Path


class _FailingProvider(AiProvider):
    def info(self) -> AiProviderInfo:
        return AiProviderInfo(
            provider_id="failing_test_provider",
            display_name="Failing Test Provider",
            kind=AiProviderKind.LOCAL_MODEL,
            status=AiProviderStatus.AVAILABLE,
            model_version="test-0",
            is_offline=True,
            requires_consent=False,
            description="Always raises to verify error handling.",
        )

    def generate(
        self,
        prompt: str,
        context: AiContextBundle,
        history: Sequence[AiMessage],
        *,
        external_consent_granted: bool = False,
    ) -> AiResponse:
        raise RuntimeError("sensitive internal detail: amount=999999")


def _build_env(
    db_connection: sqlite3.Connection,
    tmp_path: Path,
    *,
    registry: AiProviderRegistry | None = None,
) -> dict[str, Any]:
    initialize_schema(db_connection)
    audit = SqliteAuditLogger(db_connection)
    device_repo = SqliteDeviceRepository(db_connection)
    device = DeviceIdentityManager(device_repo, InMemorySecretStore()).ensure_device("Test PC")
    auth = AuthService(
        user_repo=SqliteUserRepository(db_connection),
        device_repo=device_repo,
        session_repo=SqliteSessionRepository(db_connection),
        attempt_tracker=SqliteLoginAttemptTracker(db_connection),
        password_hasher=Argon2PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1),
        audit_logger=audit,
    )
    owner_user = auth.create_user(
        username="owner",
        display_name="Owner User",
        password="StrongPassword123!",
        roles=frozenset({Role.OWNER}),
    )
    owner_ctx = auth.authenticate(
        username="owner",
        password="StrongPassword123!",
        device_id=device.id,
    ).context
    other_user = auth.create_user(
        username="auditor",
        display_name="Auditor User",
        password="AuditorPassword123!",
        roles=frozenset({Role.READ_ONLY_AUDITOR}),
        actor=owner_ctx,
    )
    other_ctx = auth.authenticate(
        username="auditor",
        password="AuditorPassword123!",
        device_id=device.id,
    ).context

    ent_repo = SqliteEnterpriseRepository(db_connection)
    ent_svc = EnterpriseService(
        enterprise_repo=ent_repo,
        assignment_repo=SqliteAssignmentRepository(db_connection),
        document_repo=SqliteDocumentRepository(db_connection),
        blob_store=LocalDocumentBlobStore(tmp_path / "vault"),
        audit_logger=audit,
    )
    tx_repo = SqliteTransactionRepository(db_connection)
    fin = FinancialService(
        account_repo=SqliteFinancialAccountRepository(db_connection),
        tx_repo=tx_repo,
        loan_repo=SqliteLoanRepository(db_connection),
        import_repo=SqliteImportJobRepository(db_connection),
        audit_logger=audit,
    )
    ds_repo = SqliteFeatureDatasetRepository(db_connection)
    pipeline = DataPipelineService(
        obs_repo=SqliteObservationRepository(db_connection),
        dataset_repo=ds_repo,
        tx_repo=tx_repo,
    )
    forecasting = ForecastingService(
        dataset_repo=ds_repo,
        forecast_repo=SqliteForecastRepository(db_connection),
        default_model=MovingAverageForecastModel(),
        audit_logger=audit,
    )
    risk_repo = SqliteRiskAssessmentRepository(db_connection)
    risk = RiskService(dataset_repo=ds_repo, risk_repo=risk_repo, audit_logger=audit)
    analytics = AnalyticsService(
        conn=db_connection,
        enterprise_repo=ent_repo,
        financial_service=fin,
        risk_repo=risk_repo,
        audit_logger=audit,
    )
    knowledge = KnowledgeService()
    ai = AiAssistantService(
        conn=db_connection,
        provider_registry=registry or build_default_provider_registry(),
        conversation_repo=SqliteAiConversationRepository(db_connection),
        knowledge_service=knowledge,
        enterprise_service=ent_svc,
        financial_service=fin,
        forecasting_service=forecasting,
        risk_service=risk,
        audit_logger=audit,
    )
    return {
        "owner_user": owner_user,
        "owner": owner_ctx,
        "other_user": other_user,
        "other": other_ctx,
        "enterprises": ent_svc,
        "financials": fin,
        "pipeline": pipeline,
        "forecasting": forecasting,
        "risk": risk,
        "analytics": analytics,
        "knowledge": knowledge,
        "ai": ai,
        "audit": audit,
    }


@pytest.mark.integration
class TestOfflineKnowledgeCenter:
    """Tests for local offline Knowledge Center corpus, search, and categories."""

    def test_all_required_categories_and_offline_access(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """All 6 required categories must have articles accessible with zero network."""

        def _block_network(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("Knowledge Center must not make network calls")

        monkeypatch.setattr(socket, "create_connection", _block_network)

        svc = KnowledgeService()
        cats = svc.list_categories()
        assert len(cats) == 6
        cat_keys = {c[0] for c in cats}
        assert cat_keys == set(KnowledgeCategory)
        for _, _, count in cats:
            assert count >= 2

        results = svc.search_articles("recovery key")
        assert results
        top = results[0]
        assert "Encryption" in top.title or "Recovery" in top.title
        assert svc.get_article(top.id) == top
        assert svc.get_related_articles(top)

    def test_search_filtering_and_empty_results(self) -> None:
        """Keyword and category filtering must work accurately and deterministically."""
        svc = KnowledgeService()
        fin_only = svc.search_articles("reversal", category=KnowledgeCategory.FINANCIAL_MANAGEMENT)
        assert fin_only
        assert all(a.category == KnowledgeCategory.FINANCIAL_MANAGEMENT for a in fin_only)

        wrong_cat = svc.search_articles("reversal", category=KnowledgeCategory.FORECASTING)
        assert wrong_cat == []

        none_found = svc.search_articles("zzznonexistenttoken999")
        assert none_found == []


@pytest.mark.integration
class TestAiAssistantService:
    """Tests for grounded offline AI, provider states, RBAC, isolation, and errors."""

    def test_grounded_financial_forecast_risk_and_report_explanations(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        """Offline explainer must cite real persisted numbers without fabrication."""
        env = _build_env(db_connection, tmp_path)
        owner = env["owner"]
        ent = env["enterprises"].create_enterprise(owner, code="ENT-A", name="Alpha Dairy")
        acct = env["financials"].create_account(
            owner,
            enterprise_id=ent.id,
            name="Cash",
            account_type=AccountType.CASH,
        )
        env["financials"].record_transaction(
            owner,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount="1250.50",
            occurred_on="2026-01-10",
            category="milk_sales",
        )
        env["financials"].record_transaction(
            owner,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.EXPENSE,
            amount="250.25",
            occurred_on="2026-01-15",
            category="feed",
        )
        ds = env["pipeline"].build_feature_dataset(
            enterprise_id=ent.id,
            location_key="test-loc",
            commodity="milk",
            start_date="2026-01-01",
            end_date="2026-03-31",
            version_tag="v1",
        )
        env["forecasting"].run_forecast(owner, enterprise_id=ent.id, dataset_id=ds.id)
        env["risk"].assess_risk(owner, enterprise_id=ent.id, dataset_id=ds.id)
        env["analytics"].create_portfolio_report(owner)

        ai: AiAssistantService = env["ai"]

        # Financial summary explanation uses exact INR figures.
        conv, _, fin_reply = ai.send_message(
            owner,
            "Summarize financials",
            enterprise_id=ent.id,
            context_scope=AiContextScope.FINANCIAL_SUMMARY,
        )
        assert "1,250.50" in fin_reply.content
        assert "250.25" in fin_reply.content
        assert "1,000.25" in fin_reply.content
        assert fin_reply.is_advisory is True
        assert "not a generative LLM" in fin_reply.content

        # Forecast explanation reuses conversation and cites real model.
        _, _, fcst_reply = ai.send_message(
            owner,
            "Explain forecast",
            conversation_id=conv.id,
            enterprise_id=ent.id,
            context_scope=AiContextScope.FORECAST,
        )
        assert "moving_average" in fcst_reply.content.lower() or "Moving Average" in fcst_reply.content

        # Risk explanation cites score & band.
        _, _, risk_reply = ai.send_message(
            owner,
            "Explain risk",
            conversation_id=conv.id,
            enterprise_id=ent.id,
            context_scope=AiContextScope.RISK,
        )
        assert "/ 100" in risk_reply.content
        assert "RISK" in risk_reply.content

        # Portfolio report (enterprise_id=None) works and cites totals.
        _, _, rep_reply = ai.send_message(
            owner,
            "Interpret report",
            enterprise_id=None,
            context_scope=AiContextScope.REPORT,
        )
        assert "Latest Portfolio Report" in rep_reply.content
        assert "1,250.50" in rep_reply.content

        # Clear conversation removes stored messages.
        assert len(ai.get_messages(owner, conv.id, enterprise_id=ent.id)) == 6
        removed = ai.clear_conversation(owner, conv.id, enterprise_id=ent.id)
        assert removed == 6
        assert ai.get_messages(owner, conv.id, enterprise_id=ent.id) == []

    def test_provider_unavailable_and_cloud_consent_gate(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Unconfigured LLM must be unavailable; cloud AI must block without consent."""

        def _block_network(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("No external network call permitted")

        monkeypatch.setattr(socket, "create_connection", _block_network)

        env = _build_env(db_connection, tmp_path)
        owner = env["owner"]
        ai: AiAssistantService = env["ai"]

        with pytest.raises(AiProviderUnavailableError):
            ai.send_message(
                owner,
                "Generate narrative",
                provider_id=UnconfiguredLocalModelProvider.PROVIDER_ID,
                context_scope=AiContextScope.GENERAL,
            )

        with pytest.raises(CloudAiConsentRequiredError):
            ai.send_message(
                owner,
                "Analyze via cloud",
                provider_id=CloudAiProviderStub.PROVIDER_ID,
                context_scope=AiContextScope.GENERAL,
                external_consent_granted=False,
            )

        # Even with explicit consent, no cloud endpoint is configured in V1.
        with pytest.raises(AiProviderUnavailableError):
            ai.send_message(
                owner,
                "Analyze via cloud with consent",
                provider_id=CloudAiProviderStub.PROVIDER_ID,
                context_scope=AiContextScope.GENERAL,
                external_consent_granted=True,
            )

        audit_events = env["audit"].list_events(limit=20)
        assert any(e.event_type == "ai.consent_blocked" for e in audit_events)

    def test_rbac_denies_unauthorized_context_access(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        """Actor lacking scope permission must be denied before reading records."""
        env = _build_env(db_connection, tmp_path)
        owner = env["owner"]
        ent = env["enterprises"].create_enterprise(owner, code="RBAC-1", name="Restricted Farm")

        limited = AuthenticatedContext(
            session_id="s-limited",
            user_id=env["other_user"].id,
            username="limited",
            display_name="Limited User",
            device_id=owner.device_id,
            roles=frozenset({Role.ENTERPRISE_USER}),
            permissions=frozenset({Permission.ENTERPRISE_READ}),
        )

        ai: AiAssistantService = env["ai"]
        # GENERAL scope works without financial/risk/forecast permissions.
        _, _, general_reply = ai.send_message(
            limited,
            "How do backups work?",
            context_scope=AiContextScope.GENERAL,
        )
        assert "backup" in general_reply.content.lower()

        for denied_scope in (
            AiContextScope.FINANCIAL_SUMMARY,
            AiContextScope.FORECAST,
            AiContextScope.RISK,
            AiContextScope.REPORT,
        ):
            with pytest.raises(AuthorizationError):
                ai.send_message(
                    limited,
                    "Show restricted data",
                    enterprise_id=ent.id,
                    context_scope=denied_scope,
                )

    def test_enterprise_and_user_data_isolation(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        """Enterprise A and B context and conversation history must never mix."""
        env = _build_env(db_connection, tmp_path)
        owner = env["owner"]
        other = env["other"]
        ent_a = env["enterprises"].create_enterprise(owner, code="ISO-A", name="Enterprise Alpha")
        ent_b = env["enterprises"].create_enterprise(owner, code="ISO-B", name="Enterprise Beta")
        acct_a = env["financials"].create_account(
            owner,
            enterprise_id=ent_a.id,
            name="Cash A",
            account_type=AccountType.CASH,
        )
        acct_b = env["financials"].create_account(
            owner,
            enterprise_id=ent_b.id,
            name="Cash B",
            account_type=AccountType.CASH,
        )
        env["financials"].record_transaction(
            owner,
            enterprise_id=ent_a.id,
            account_id=acct_a.id,
            tx_type=TransactionType.INCOME,
            amount="1111.00",
            occurred_on="2026-01-10",
        )
        env["financials"].record_transaction(
            owner,
            enterprise_id=ent_b.id,
            account_id=acct_b.id,
            tx_type=TransactionType.INCOME,
            amount="9999.00",
            occurred_on="2026-01-10",
        )

        ai: AiAssistantService = env["ai"]
        conv_a, _, reply_a = ai.send_message(
            owner,
            "Summarize Alpha",
            enterprise_id=ent_a.id,
            context_scope=AiContextScope.FINANCIAL_SUMMARY,
        )
        assert "1,111.00" in reply_a.content
        assert "9,999.00" not in reply_a.content

        # Enterprise-scoped report must NOT leak Enterprise Beta's totals.
        _, _, rep_a = ai.send_message(
            owner,
            "Summarize enterprise report",
            enterprise_id=ent_a.id,
            context_scope=AiContextScope.REPORT,
        )
        assert "1,111.00" in rep_a.content
        assert "9,999.00" not in rep_a.content

        # Cross-enterprise conversation access is rejected.
        with pytest.raises(ValueError, match="different enterprise"):
            ai.get_messages(owner, conv_a.id, enterprise_id=ent_b.id)
        with pytest.raises(ValueError, match="different enterprise"):
            ai.send_message(
                owner,
                "Try leaking across enterprises",
                conversation_id=conv_a.id,
                enterprise_id=ent_b.id,
            )

        # Listing filtered by Enterprise B returns empty.
        assert ai.list_conversations(owner, enterprise_id=ent_b.id, filter_by_enterprise=True) == []

        # Another user cannot read or clear Owner's conversation.
        with pytest.raises(ValueError, match="Conversation not found"):
            ai.get_messages(other, conv_a.id, enterprise_id=ent_a.id)
        with pytest.raises(ValueError, match="Conversation not found"):
            ai.clear_conversation(other, conv_a.id, enterprise_id=ent_a.id)

    def test_provider_exception_is_sanitized_and_no_sensitive_logs(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        """Unexpected provider errors must be sanitized and sensitive data never logged."""
        captured: list[dict[str, Any]] = []

        def _capture(
            _logger: Any,
            _name: str,
            event_dict: MutableMapping[str, Any],
        ) -> MutableMapping[str, Any]:
            captured.append(dict(event_dict))
            raise structlog.DropEvent

        structlog.configure(processors=[_capture])
        try:
            reg = AiProviderRegistry(
                providers=[LocalGroundedExplainerProvider(), _FailingProvider()],
                default_id="failing_test_provider",
            )
            env = _build_env(db_connection, tmp_path, registry=reg)
            owner = env["owner"]
            ai: AiAssistantService = env["ai"]

            with pytest.raises(AiError, match="internal error"):
                ai.send_message(
                    owner,
                    "SUPER_SECRET_PROMPT_MARKER_777",
                    context_scope=AiContextScope.GENERAL,
                )

            convs = ai.list_conversations(owner)
            assert len(convs) == 1
            msgs = ai.get_messages(owner, convs[0].id)
            assert msgs[-1].role == AiMessageRole.ERROR
            assert "999999" not in msgs[-1].content

            joined_logs = repr(captured)
            assert "SUPER_SECRET_PROMPT_MARKER_777" not in joined_logs
            assert "999999" not in joined_logs
        finally:
            structlog.reset_defaults()
