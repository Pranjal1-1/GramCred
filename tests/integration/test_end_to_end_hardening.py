"""End-to-end hardening test chaining every stage from v0 through v10 + backup/diagnostics."""

from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING

import pytest

from gramcred.application.analytics_service import AnalyticsService
from gramcred.application.auth_service import AuthService
from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.financial_service import FinancialService
from gramcred.application.forecasting_service import ForecastingService
from gramcred.application.pipeline_service import (
    DataPipelineService,
    generate_synthetic_commodities,
    generate_synthetic_weather,
)
from gramcred.application.risk_service import RiskService
from gramcred.application.sync_service import SyncService
from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import Role
from gramcred.infrastructure.backup import SqliteBackupService
from gramcred.infrastructure.database.engine import check_integrity, initialize_schema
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
from gramcred.infrastructure.database.migrations import LATEST_SCHEMA_VERSION
from gramcred.infrastructure.database.pipeline_repositories import (
    SqliteFeatureDatasetRepository,
    SqliteObservationRepository,
)
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.database.risk_repositories import SqliteRiskAssessmentRepository
from gramcred.infrastructure.diagnostics import collect_diagnostics
from gramcred.infrastructure.ml import MovingAverageForecastModel
from gramcred.infrastructure.security import (
    Argon2PasswordHasher,
    DeviceIdentityManager,
    InMemorySecretStore,
)
from gramcred.infrastructure.security.encryption import AesGcmEncryptor
from gramcred.infrastructure.storage import LocalDocumentBlobStore

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path


@pytest.mark.integration
class TestEndToEndHardening:
    """Exercises full offline workflow, backup/restore, and secret-free diagnostics."""

    def test_full_platform_workflow_and_secret_free_diagnostics(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        initialize_schema(db_connection)
        secret_store = InMemorySecretStore()
        audit = SqliteAuditLogger(db_connection)

        # Stage 4: Auth + Device Identity
        device_repo = SqliteDeviceRepository(db_connection)
        device = DeviceIdentityManager(device_repo, secret_store).ensure_device("Hardening PC")
        auth = AuthService(
            user_repo=SqliteUserRepository(db_connection),
            device_repo=device_repo,
            session_repo=SqliteSessionRepository(db_connection),
            attempt_tracker=SqliteLoginAttemptTracker(db_connection),
            password_hasher=Argon2PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1),
            audit_logger=audit,
        )
        password = "UltraSecretOwnerPassword!"
        auth.create_user(
            username="owner",
            display_name="Owner",
            password=password,
            roles=frozenset({Role.OWNER}),
        )
        session = auth.authenticate(username="owner", password=password, device_id=device.id)
        actor = session.context

        # Stage 5: Enterprise
        ent_repo = SqliteEnterpriseRepository(db_connection)
        ent_svc = EnterpriseService(
            enterprise_repo=ent_repo,
            assignment_repo=SqliteAssignmentRepository(db_connection),
            document_repo=SqliteDocumentRepository(db_connection),
            blob_store=LocalDocumentBlobStore(tmp_path / "docs"),
            audit_logger=audit,
        )
        ent = ent_svc.create_enterprise(actor, code="E2E-1", name="Complete Farm", sector="Dairy")

        # Stage 6: Financial Ledger
        tx_repo = SqliteTransactionRepository(db_connection)
        fin = FinancialService(
            account_repo=SqliteFinancialAccountRepository(db_connection),
            tx_repo=tx_repo,
            loan_repo=SqliteLoanRepository(db_connection),
            import_repo=SqliteImportJobRepository(db_connection),
            audit_logger=audit,
        )
        acct = fin.create_account(actor, enterprise_id=ent.id, name="Cash", account_type=AccountType.CASH)
        for month in ("2026-07", "2026-08", "2026-09", "2026-10"):
            fin.record_transaction(
                actor,
                enterprise_id=ent.id,
                account_id=acct.id,
                tx_type=TransactionType.INCOME,
                amount="1000.00",
                occurred_on=f"{month}-10",
                category="sales",
            )

        # Stage 7: Data Pipeline
        obs_repo = SqliteObservationRepository(db_connection)
        ds_repo = SqliteFeatureDatasetRepository(db_connection)
        obs_repo.save_weather(generate_synthetic_weather("varanasi", date(2026, 7, 1), 120, seed=1))
        obs_repo.save_commodities(generate_synthetic_commodities("wheat", "varanasi", date(2026, 7, 1), 120, seed=1))
        pipeline = DataPipelineService(obs_repo=obs_repo, dataset_repo=ds_repo, tx_repo=tx_repo)
        dataset = pipeline.build_feature_dataset(
            enterprise_id=ent.id,
            location_key="varanasi",
            commodity="wheat",
            start_date="2026-07-01",
            end_date="2026-10-31",
        )

        # Stage 8: Forecasting
        fc_svc = ForecastingService(
            dataset_repo=ds_repo,
            forecast_repo=SqliteForecastRepository(db_connection),
            default_model=MovingAverageForecastModel(window=2),
            audit_logger=audit,
        )
        fc_svc.run_forecast(actor, enterprise_id=ent.id, dataset_id=dataset.id, horizon_months=2)

        # Stage 9: Risk
        risk_repo = SqliteRiskAssessmentRepository(db_connection)
        RiskService(dataset_repo=ds_repo, risk_repo=risk_repo, audit_logger=audit).assess_risk(
            actor,
            enterprise_id=ent.id,
            dataset_id=dataset.id,
        )

        # Stage 10: Analytics & Report
        AnalyticsService(
            conn=db_connection,
            enterprise_repo=ent_repo,
            financial_service=fin,
            risk_repo=risk_repo,
            audit_logger=audit,
        ).create_portfolio_report(actor)

        # Stage 11: Encrypted Sync Queue
        enc = AesGcmEncryptor.from_secret_store(secret_store)
        SyncService(conn=db_connection, encryptor=enc, audit_logger=audit).enqueue_event(
            entity_type="enterprise",
            entity_id=ent.id,
            operation="create",
            version=1,
            device_id=device.id,
            payload={"name": ent.name},
        )

        # Stage 3: Online Backup + Verify
        backup_svc = SqliteBackupService(db_connection, tmp_path / "backups", audit_logger=audit)
        backup = backup_svc.create_backup(note="E2E checkpoint")
        assert backup_svc.verify_backup(backup.id) is True

        # Stage 12: Secret-free Diagnostics & Structural Integrity
        assert check_integrity(db_connection).ok
        diag = collect_diagnostics(db_connection)
        diag_text = json.dumps(diag)
        assert password not in diag_text
        assert session.access_token not in diag_text
        assert "Complete Farm" not in diag_text
        assert diag["database"]["schema_version"] == LATEST_SCHEMA_VERSION
        assert diag["database"]["integrity_ok"] is True
        assert diag["counts"]["enterprises"] == 1
        assert diag["counts"]["transactions"] == 4
        assert diag["counts"]["backups"] == 1
        assert diag["counts"]["sync_pending"] == 1
