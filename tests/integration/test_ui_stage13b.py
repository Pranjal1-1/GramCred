"""UI integration tests for Stage 13B dialogs, pages, and MainWindow.bind_services()."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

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
from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import Role
from gramcred.infrastructure.ai import build_default_provider_registry
from gramcred.infrastructure.backup import EncryptedBackupService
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
    AesGcmEncryptor,
    Argon2PasswordHasher,
    DeviceIdentityManager,
    InMemorySecretStore,
    KeyManager,
)
from gramcred.infrastructure.storage import EncryptedDocumentBlobStore
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.main_window import MainWindow
from gramcred.presentation.pages.auth_dialogs import RecoveryKeyDialog
from gramcred.presentation.services import AppServices

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from gramcred.infrastructure.config import AppConfig


@pytest.mark.ui
class TestStage13BUiIntegration:
    """Verifies RecoveryKeyDialog gate and full MainWindow binding to real services."""

    def test_recovery_key_dialog_requires_acknowledgement(self, qtbot: QtBot) -> None:
        dlg = RecoveryKeyDialog("AAAA-BBBB-CCCC-DDDD")
        qtbot.addWidget(dlg)
        assert not dlg._confirm_btn.isEnabled()

        dlg._ack_checkbox.setChecked(True)
        assert dlg._confirm_btn.isEnabled()

    def test_main_window_binds_all_live_pages(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        test_config: AppConfig,
        tmp_path: Path,
    ) -> None:
        initialize_schema(db_connection)
        secret_store = InMemorySecretStore()
        km = KeyManager(
            tmp_path / "keys",
            secret_store,
            kdf_time_cost=1,
            kdf_memory_cost=8192,
            kdf_parallelism=1,
        )
        km.initialize()
        audit = SqliteAuditLogger(db_connection)
        device_repo = SqliteDeviceRepository(db_connection)
        device = DeviceIdentityManager(device_repo, secret_store).ensure_device("UI Test PC")
        auth = AuthService(
            user_repo=SqliteUserRepository(db_connection),
            device_repo=device_repo,
            session_repo=SqliteSessionRepository(db_connection),
            attempt_tracker=SqliteLoginAttemptTracker(db_connection),
            password_hasher=Argon2PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1),
            audit_logger=audit,
        )
        auth.create_user(
            username="owner",
            display_name="Owner",
            password="StrongOwnerPassword!",
            roles=frozenset({Role.OWNER}),
        )
        actor = auth.authenticate(
            username="owner",
            password="StrongOwnerPassword!",
            device_id=device.id,
        ).context

        ent_repo = SqliteEnterpriseRepository(db_connection)
        ent_svc = EnterpriseService(
            enterprise_repo=ent_repo,
            assignment_repo=SqliteAssignmentRepository(db_connection),
            document_repo=SqliteDocumentRepository(db_connection),
            blob_store=EncryptedDocumentBlobStore(tmp_path / "vault", km),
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
        obs_repo = SqliteObservationRepository(db_connection)
        pipeline = DataPipelineService(obs_repo=obs_repo, dataset_repo=ds_repo, tx_repo=tx_repo)
        forecasting = ForecastingService(
            dataset_repo=ds_repo,
            forecast_repo=SqliteForecastRepository(db_connection),
            default_model=MovingAverageForecastModel(window=2),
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
        sync = SyncService(
            conn=db_connection,
            encryptor=AesGcmEncryptor.from_secret_store(secret_store),
            audit_logger=audit,
        )
        backups = EncryptedBackupService(db_connection, tmp_path / "backups", km, audit_logger=audit)
        knowledge = KnowledgeService()
        ai = AiAssistantService(
            conn=db_connection,
            provider_registry=build_default_provider_registry(),
            conversation_repo=SqliteAiConversationRepository(db_connection),
            knowledge_service=knowledge,
            enterprise_service=ent_svc,
            financial_service=fin,
            forecasting_service=forecasting,
            risk_service=risk,
            audit_logger=audit,
        )

        services = AppServices(
            conn=db_connection,
            data_dir=tmp_path,
            auth=auth,
            enterprises=ent_svc,
            financials=fin,
            pipeline=pipeline,
            forecasting=forecasting,
            risk=risk,
            analytics=analytics,
            sync=sync,
            backups=backups,
            knowledge=knowledge,
            ai=ai,
            key_manager=km,
        )

        # Seed real records and verify every page displays them accurately.
        ent = ent_svc.create_enterprise(actor, code="UI-1", name="Sunrise Dairy", sector="Dairy")
        acct = fin.create_account(
            actor,
            enterprise_id=ent.id,
            name="Cash",
            account_type=AccountType.CASH,
        )
        fin.record_transaction(
            actor,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount="3500.00",
            occurred_on="2026-12-01",
            category="milk",
        )
        dataset = pipeline.build_feature_dataset(
            enterprise_id=ent.id,
            location_key="default",
            commodity="general",
            start_date="2026-01-01",
            end_date="2026-12-31",
        )
        forecasting.run_forecast(actor, enterprise_id=ent.id, dataset_id=dataset.id, horizon_months=3)
        risk.assess_risk(actor, enterprise_id=ent.id, dataset_id=dataset.id)
        analytics.create_portfolio_report(actor, title="Q4 Portfolio")
        backups.create_backup(note="UI backup")

        window = MainWindow(config=test_config, theme=ThemeEngine(mode=ThemeMode.LIGHT))
        qtbot.addWidget(window)
        window.bind_services(services, actor)

        assert not window._dashboard_page._kpi_container.isHidden()
        assert window._dashboard_page._cards["active_enterprises"]._value.text() == "1 / 1"
        assert "3,500.00" in window._dashboard_page._cards["total_income"]._value.text()

        # Verify lazy first-visit binding populates each page on navigation.
        window._navigate_to("enterprises")
        assert window._enterprises_page._table.rowCount() == 1
        window._navigate_to("financials")
        assert window._financials_page._table.rowCount() == 1
        window._navigate_to("forecasting")
        assert window._forecasting_page._table.rowCount() == 3
        window._navigate_to("reports")
        assert window._reports_page._table.rowCount() == 1
        window._navigate_to("admin")
        assert window._admin_page._backups_table.rowCount() == 1
        assert "schema_version" in window._admin_page._diag_view.toPlainText()
        assert "Sunrise Dairy" not in window._admin_page._diag_view.toPlainText()
