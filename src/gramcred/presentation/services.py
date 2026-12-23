"""Presentation service bundle passed to MainWindow after authentication."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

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
    from gramcred.domain.ports import BackupService
    from gramcred.infrastructure.security.key_manager import KeyManager


@dataclass(frozen=True)
class AppServices:
    """Cohesive dependency container for PySide6 pages (no SQL in UI code)."""

    conn: sqlite3.Connection
    data_dir: Path
    auth: AuthService
    enterprises: EnterpriseService
    financials: FinancialService
    pipeline: DataPipelineService
    forecasting: ForecastingService
    risk: RiskService
    analytics: AnalyticsService
    sync: SyncService
    backups: BackupService
    knowledge: KnowledgeService
    ai: AiAssistantService
    key_manager: KeyManager | None = None
