"""Encrypted application service wiring and startup helpers (Stage 13C)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from gramcred.application.ai_service import AiAssistantService
from gramcred.application.analytics_service import AnalyticsService
from gramcred.application.auth_service import AuthService
from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.financial_service import FinancialService
from gramcred.application.forecasting_service import ForecastingService
from gramcred.application.knowledge_service import KnowledgeService
from gramcred.application.pipeline_service import DataPipelineService
from gramcred.application.risk_service import RiskService
from gramcred.application.sync_service import SyncService
from gramcred.infrastructure.ai import build_default_provider_registry
from gramcred.infrastructure.backup import EncryptedBackupService
from gramcred.infrastructure.database.ai_repositories import SqliteAiConversationRepository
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
    AesGcmEncryptor,
    Argon2PasswordHasher,
    DeviceIdentityManager,
    KeyManager,
)
from gramcred.infrastructure.storage import EncryptedDocumentBlobStore
from gramcred.presentation.services import AppServices

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

    from gramcred.domain.ports import SecretStore


def build_services_for_connection(
    conn: sqlite3.Connection,
    *,
    data_dir: Path,
    secret_store: SecretStore,
    key_manager: KeyManager,
) -> tuple[AppServices, str]:
    """Wire all application services onto an open encrypted SQLite connection.

    Returns ``(services, local_device_id)``.
    """
    audit = SqliteAuditLogger(conn)
    device_repo = SqliteDeviceRepository(conn)
    device = DeviceIdentityManager(device_repo, secret_store).ensure_device("GramCred Desktop")
    auth = AuthService(
        user_repo=SqliteUserRepository(conn),
        device_repo=device_repo,
        session_repo=SqliteSessionRepository(conn),
        attempt_tracker=SqliteLoginAttemptTracker(conn),
        password_hasher=Argon2PasswordHasher(),
        audit_logger=audit,
    )
    ent_repo = SqliteEnterpriseRepository(conn)
    enterprises = EnterpriseService(
        enterprise_repo=ent_repo,
        assignment_repo=SqliteAssignmentRepository(conn),
        document_repo=SqliteDocumentRepository(conn),
        blob_store=EncryptedDocumentBlobStore(data_dir / "vault", key_manager),
        audit_logger=audit,
    )
    tx_repo = SqliteTransactionRepository(conn)
    financials = FinancialService(
        account_repo=SqliteFinancialAccountRepository(conn),
        tx_repo=tx_repo,
        loan_repo=SqliteLoanRepository(conn),
        import_repo=SqliteImportJobRepository(conn),
        audit_logger=audit,
    )
    ds_repo = SqliteFeatureDatasetRepository(conn)
    pipeline = DataPipelineService(
        obs_repo=SqliteObservationRepository(conn),
        dataset_repo=ds_repo,
        tx_repo=tx_repo,
    )
    forecasting = ForecastingService(
        dataset_repo=ds_repo,
        forecast_repo=SqliteForecastRepository(conn),
        default_model=MovingAverageForecastModel(),
        audit_logger=audit,
    )
    risk_repo = SqliteRiskAssessmentRepository(conn)
    risk = RiskService(dataset_repo=ds_repo, risk_repo=risk_repo, audit_logger=audit)
    analytics = AnalyticsService(
        conn=conn,
        enterprise_repo=ent_repo,
        financial_service=financials,
        risk_repo=risk_repo,
        audit_logger=audit,
    )
    _, sync_key = key_manager.get_subkey("sync")
    sync = SyncService(
        conn=conn,
        encryptor=AesGcmEncryptor(sync_key),
        audit_logger=audit,
    )
    backups = EncryptedBackupService(
        conn,
        data_dir / "backups",
        key_manager,
        audit_logger=audit,
    )
    knowledge = KnowledgeService()
    ai = AiAssistantService(
        conn=conn,
        provider_registry=build_default_provider_registry(),
        conversation_repo=SqliteAiConversationRepository(conn),
        knowledge_service=knowledge,
        enterprise_service=enterprises,
        financial_service=financials,
        forecasting_service=forecasting,
        risk_service=risk,
        audit_logger=audit,
    )
    services = AppServices(
        conn=conn,
        data_dir=data_dir,
        auth=auth,
        enterprises=enterprises,
        financials=financials,
        pipeline=pipeline,
        forecasting=forecasting,
        risk=risk,
        analytics=analytics,
        sync=sync,
        backups=backups,
        knowledge=knowledge,
        ai=ai,
        key_manager=key_manager,
    )
    return services, device.id
