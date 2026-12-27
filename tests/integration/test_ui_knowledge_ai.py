"""UI integration tests for sidebar navigation, Knowledge Center, and AI Assistant."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from gramcred.domain.entities.ai import AiContextScope
from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import AuthenticatedContext, Permission, Role
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.security import InMemorySecretStore, KeyManager
from gramcred.presentation.bootstrap_flow import build_services_for_connection
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.main_window import MainWindow

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from gramcred.infrastructure.config import AppConfig


def _setup_window(
    qtbot: QtBot,
    db_connection: sqlite3.Connection,
    test_config: AppConfig,
    tmp_path: Path,
) -> tuple[MainWindow, AuthenticatedContext]:
    initialize_schema(db_connection)
    secret_store = InMemorySecretStore()
    km = KeyManager(tmp_path / "keys", secret_store, kdf_time_cost=1, kdf_memory_cost=8192, kdf_parallelism=1)
    km.initialize()
    services, device_id = build_services_for_connection(
        db_connection,
        data_dir=tmp_path,
        secret_store=secret_store,
        key_manager=km,
    )
    services.auth.create_user(
        username="owner",
        display_name="Owner",
        password="OwnerPassword123!",
        roles=frozenset({Role.OWNER}),
    )
    actor = services.auth.authenticate(
        username="owner",
        password="OwnerPassword123!",
        device_id=device_id,
    ).context

    window = MainWindow(config=test_config, theme=ThemeEngine(mode=ThemeMode.LIGHT))
    qtbot.addWidget(window)
    window.bind_services(services, actor)
    return window, actor


@pytest.mark.ui
class TestKnowledgeAndAiUi:
    """End-to-end UI tests for Knowledge Center and AI Assistant pages."""

    def test_sidebar_enables_and_navigates_to_knowledge_and_ai(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        test_config: AppConfig,
        tmp_path: Path,
    ) -> None:
        """Knowledge and AI Assistant sidebar buttons must be enabled and clickable."""
        window, _ = _setup_window(qtbot, db_connection, test_config, tmp_path)

        k_btn = window._sidebar._buttons["knowledge"]
        ai_btn = window._sidebar._buttons["ai"]
        assert k_btn.isEnabled()
        assert ai_btn.isEnabled()

        QTest.mouseClick(k_btn, Qt.MouseButton.LeftButton)
        assert window.current_page == "knowledge"
        assert window._top_bar._context_label.text() == "Knowledge"
        assert window._content_stack.currentWidget() is window._knowledge_page

        QTest.mouseClick(ai_btn, Qt.MouseButton.LeftButton)
        assert window.current_page == "ai"
        assert window._top_bar._context_label.text() == "AI Assistant"
        assert window._content_stack.currentWidget() is window._ai_page

    def test_knowledge_page_search_filter_empty_and_related(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        test_config: AppConfig,
        tmp_path: Path,
    ) -> None:
        """KnowledgePage supports offline search, category filtering, empty state, and reader."""
        window, _ = _setup_window(qtbot, db_connection, test_config, tmp_path)
        page = window._knowledge_page
        window._navigate_to("knowledge")

        assert page._offline_badge.text() == "Offline Ready"
        assert len(page.visible_articles) >= 12
        assert page.current_article is not None

        # Search filters articles live.
        page._search_input.setText("recovery key")
        assert page.visible_articles
        assert "Recovery" in page._reader.toPlainText() or "Encryption" in page._reader.toPlainText()

        # Empty search result shows empty state.
        page._search_input.setText("nonexistent_zzz_query_123")
        assert page.visible_articles == []
        assert page._empty_state.isVisibleTo(page)

        # Clear restores full offline catalog.
        QTest.mouseClick(page._clear_btn, Qt.MouseButton.LeftButton)
        assert len(page.visible_articles) >= 12
        assert page.current_article is not None

        # Category filter scopes article list to Forecasting.
        for idx in range(page._category_list.count()):
            item = page._category_list.item(idx)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == "forecasting":
                page._category_list.setCurrentRow(idx)
                break
        assert page.visible_articles
        assert all(a.category.value == "forecasting" for a in page.visible_articles)

        # Open specific article by ID via related navigation helper.
        assert page.open_article_by_id("tut-backups-recovery") is True
        assert page.current_article is not None
        assert page.current_article.id == "tut-backups-recovery"

    def test_ai_assistant_ui_grounded_unavailable_consent_isolation_and_rbac(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        test_config: AppConfig,
        tmp_path: Path,
    ) -> None:
        """AiAssistantPage handles grounded analysis, unavailable/consent states, isolation, and clear."""
        window, actor = _setup_window(qtbot, db_connection, test_config, tmp_path)
        assert window._enterprise_service is not None
        window._navigate_to("ai")
        page = window._ai_page
        services = page._services
        assert services is not None

        ent_a = services.enterprises.create_enterprise(actor, code="UIA", name="Alpha Co")
        ent_b = services.enterprises.create_enterprise(actor, code="UIB", name="Beta Co")
        acct_a = services.financials.create_account(
            actor,
            enterprise_id=ent_a.id,
            name="Cash",
            account_type=AccountType.CASH,
        )
        services.financials.record_transaction(
            actor,
            enterprise_id=ent_a.id,
            account_id=acct_a.id,
            tx_type=TransactionType.INCOME,
            amount="4321.00",
            occurred_on="2026-01-10",
        )
        page.refresh()
        window._navigate_to("ai")

        # Select Enterprise Alpha and Financial Summary scope.
        for idx in range(page._enterprise_combo.count()):
            if page._enterprise_combo.itemData(idx) == ent_a.id:
                page._enterprise_combo.setCurrentIndex(idx)
                break
        for idx in range(page._scope_combo.count()):
            if page._scope_combo.itemData(idx) == AiContextScope.FINANCIAL_SUMMARY.value:
                page._scope_combo.setCurrentIndex(idx)
                break

        page._prompt_input.setText("Summarize Alpha financials")
        QTest.mouseClick(page._send_btn, Qt.MouseButton.LeftButton)
        qtbot.waitUntil(lambda: page._send_btn.isEnabled(), timeout=5000)
        rendered = page._chat_view.toPlainText()
        assert "4,321.00" in rendered
        assert "ADVISORY ONLY" in rendered

        # Switch to Enterprise Beta — conversation history is isolated.
        for idx in range(page._enterprise_combo.count()):
            if page._enterprise_combo.itemData(idx) == ent_b.id:
                page._enterprise_combo.setCurrentIndex(idx)
                break
        assert page._history_list.count() == 0
        assert "4,321.00" not in page._chat_view.toPlainText()

        # Switch to unconfigured local LLM -> shows unavailable indicator & error banner.
        for idx in range(page._provider_combo.count()):
            if page._provider_combo.itemData(idx) == "local_llm_unconfigured":
                page._provider_combo.setCurrentIndex(idx)
                break
        assert "UNAVAILABLE" in page._provider_badge.text()
        page._prompt_input.setText("Test unavailable model")
        QTest.mouseClick(page._send_btn, Qt.MouseButton.LeftButton)
        qtbot.waitUntil(lambda: page._send_btn.isEnabled(), timeout=5000)
        assert page._error_banner.isVisibleTo(page)
        assert "configured" in page._error_banner.text().lower()

        # Switch to cloud AI -> consent checkbox visible and unchecked; blocks send.
        for idx in range(page._provider_combo.count()):
            if page._provider_combo.itemData(idx) == "cloud_api_future":
                page._provider_combo.setCurrentIndex(idx)
                break
        assert page._consent_checkbox.isVisibleTo(page)
        assert not page._consent_checkbox.isChecked()
        page._prompt_input.setText("Test cloud without consent")
        QTest.mouseClick(page._send_btn, Qt.MouseButton.LeftButton)
        qtbot.waitUntil(lambda: page._send_btn.isEnabled(), timeout=5000)
        assert page._error_banner.isVisibleTo(page)
        assert "consent" in page._error_banner.text().lower()

        # Clear conversation removes messages cleanly after confirmation.
        from PySide6.QtWidgets import QMessageBox

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(
                QMessageBox,
                "question",
                lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
            )
            QTest.mouseClick(page._clear_btn, Qt.MouseButton.LeftButton)
        assert "Ready to assist offline" in page._chat_view.toPlainText()

        # RBAC check: restricted actor sees permission denied banner.
        limited = AuthenticatedContext(
            session_id="s-ui-limited",
            user_id=actor.user_id,
            username="limited",
            display_name="Limited",
            device_id=actor.device_id,
            roles=frozenset({Role.ENTERPRISE_USER}),
            permissions=frozenset({Permission.ENTERPRISE_READ}),
        )
        page.bind(services, limited)
        for idx in range(page._provider_combo.count()):
            if page._provider_combo.itemData(idx) == "offline_grounded_explainer":
                page._provider_combo.setCurrentIndex(idx)
                break
        for idx in range(page._enterprise_combo.count()):
            if page._enterprise_combo.itemData(idx) == ent_a.id:
                page._enterprise_combo.setCurrentIndex(idx)
                break
        for idx in range(page._scope_combo.count()):
            if page._scope_combo.itemData(idx) == AiContextScope.FINANCIAL_SUMMARY.value:
                page._scope_combo.setCurrentIndex(idx)
                break
        page._prompt_input.setText("Try restricted financials")
        QTest.mouseClick(page._send_btn, Qt.MouseButton.LeftButton)
        qtbot.waitUntil(lambda: page._send_btn.isEnabled(), timeout=5000)
        assert page._error_banner.isVisibleTo(page)
        assert "permission denied" in page._error_banner.text().lower()
