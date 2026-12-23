"""Integration tests for synthetic generators, connector resilience, and feature datasets."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest

from gramcred.application.enterprise_service import EnterpriseService
from gramcred.application.financial_service import FinancialService
from gramcred.application.pipeline_service import (
    DataPipelineService,
    generate_synthetic_commodities,
    generate_synthetic_crops,
    generate_synthetic_weather,
)
from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import (
    AuthenticatedContext,
    Role,
    permissions_for_roles,
)
from gramcred.domain.ports.pipeline import WeatherConnector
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
from gramcred.infrastructure.database.pipeline_repositories import (
    SqliteFeatureDatasetRepository,
    SqliteObservationRepository,
)
from gramcred.infrastructure.database.repositories import SqliteAuditLogger
from gramcred.infrastructure.storage import LocalDocumentBlobStore

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

    from gramcred.domain.entities.pipeline import WeatherObservation


class _FailingWeatherConnector(WeatherConnector):
    @property
    def source_name(self) -> str:
        return "flaky-api"

    def fetch(self, location_key: str, start_date: str, end_date: str) -> list[WeatherObservation]:
        raise ConnectionError("Offline")


@pytest.mark.integration
class TestDataPipelineService:
    """Verifies idempotent ingestion, graceful degradation, and reproducible features."""

    def test_reproducible_feature_dataset_and_offline_fallback(
        self,
        db_connection: sqlite3.Connection,
        tmp_path: Path,
    ) -> None:
        initialize_schema(db_connection)
        audit = SqliteAuditLogger(db_connection)
        owner = AuthenticatedContext(
            session_id="s-1",
            user_id="u-1",
            username="owner",
            display_name="Owner",
            device_id="d-1",
            roles=frozenset({Role.OWNER}),
            permissions=permissions_for_roles({Role.OWNER}),
        )
        ent = EnterpriseService(
            enterprise_repo=SqliteEnterpriseRepository(db_connection),
            assignment_repo=SqliteAssignmentRepository(db_connection),
            document_repo=SqliteDocumentRepository(db_connection),
            blob_store=LocalDocumentBlobStore(tmp_path / "docs"),
            audit_logger=audit,
        ).create_enterprise(owner, code="PIPE-1", name="Pipe Co-op")

        tx_repo = SqliteTransactionRepository(db_connection)
        fin = FinancialService(
            account_repo=SqliteFinancialAccountRepository(db_connection),
            tx_repo=tx_repo,
            loan_repo=SqliteLoanRepository(db_connection),
            import_repo=SqliteImportJobRepository(db_connection),
            audit_logger=audit,
        )
        acct = fin.create_account(
            owner,
            enterprise_id=ent.id,
            name="Cash",
            account_type=AccountType.CASH,
        )
        fin.record_transaction(
            owner,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount="1500.00",
            occurred_on="2026-07-10",
            category="harvest",
        )
        fin.record_transaction(
            owner,
            enterprise_id=ent.id,
            account_id=acct.id,
            tx_type=TransactionType.EXPENSE,
            amount="400.00",
            occurred_on="2026-07-15",
            category="labor",
        )

        obs_repo = SqliteObservationRepository(db_connection)
        ds_repo = SqliteFeatureDatasetRepository(db_connection)

        weather = generate_synthetic_weather("varanasi", date(2026, 7, 1), 30, seed=7)
        commodities = generate_synthetic_commodities("wheat", "varanasi", date(2026, 7, 1), 30, seed=7)
        crops = generate_synthetic_crops("wheat", "varanasi", [("rabi", "2026-07-01")], seed=7)

        assert obs_repo.save_weather(weather) == 30
        assert obs_repo.save_weather(weather) == 0  # Idempotent re-ingest
        assert obs_repo.save_commodities(commodities) == 30
        assert obs_repo.save_crops(crops) == 1

        pipeline = DataPipelineService(
            obs_repo=obs_repo,
            dataset_repo=ds_repo,
            tx_repo=tx_repo,
            weather_connector=_FailingWeatherConnector(),
        )
        saved, stale = pipeline.sync_weather("varanasi", "2026-07-01", "2026-07-30")
        assert saved == 0 and stale is True

        d1 = pipeline.build_feature_dataset(
            enterprise_id=ent.id,
            location_key="varanasi",
            commodity="wheat",
            start_date="2026-07-01",
            end_date="2026-07-31",
            version_tag="v1",
            stale_flag=stale,
        )
        d2 = pipeline.build_feature_dataset(
            enterprise_id=ent.id,
            location_key="varanasi",
            commodity="wheat",
            start_date="2026-07-01",
            end_date="2026-07-31",
            version_tag="v1",
            stale_flag=stale,
        )
        assert d1.content_sha256 == d2.content_sha256
        assert d1.row_count == 1
        assert d1.rows[0]["net_cash_flow_minor"] == 110000
        assert d1.rows[0]["data_stale"] is True
