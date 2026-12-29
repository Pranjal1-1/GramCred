"""Integration tests for Stage E UI redesign: Knowledge, AI, Documents, Admin, Settings."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QMessageBox

from gramcred.domain.entities.ai import AiContextScope
from gramcred.domain.entities.financial import AccountType, TransactionType
from gramcred.domain.entities.identity import AuthenticatedContext, Permission, Role
from gramcred.infrastructure.database.engine import initialize_schema
from gramcred.infrastructure.security import InMemorySecretStore, KeyManager
from gramcred.presentation.bootstrap_flow import build_services_for_connection
from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode
from gramcred.presentation.design_system.tokens import DARK_PALETTE, LIGHT_PALETTE
from gramcred.presentation.main_window import MainWindow
from gramcred.presentation.pages.auth_dialogs import RecoveryKeyDialog

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from gramcred.infrastructure.config import AppConfig
    from gramcred.presentation.services import AppServices


def _build_window(
    qtbot: QtBot,
    db_connection: sqlite3.Connection,
    test_config: AppConfig,
    tmp_path: Path,
) -> tuple[MainWindow, AppServices, AuthenticatedContext]:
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
    services, device_id = build_services_for_connection(
        db_connection,
        data_dir=tmp_path,
        secret_store=secret_store,
        key_manager=km,
    )
    services.auth.create_user(
        username="owner",
        display_name="Owner User",
        password="StrongOwnerPassword1!",
        roles=frozenset({Role.OWNER}),
    )
    actor = services.auth.authenticate(
        username="owner",
        password="StrongOwnerPassword1!",
        device_id=device_id,
    ).context
    window = MainWindow(config=test_config, theme=ThemeEngine(mode=ThemeMode.LIGHT))
    qtbot.addWidget(window)
    window.bind_services(services, actor)
    return window, services, actor


@pytest.mark.ui
class TestStageEUiRedesign:
    """Covers Stage E pages, confirmations, RBAC, isolation, and theme switching."""

    def test_knowledge_kpis_empty_reset_and_related_grid(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        test_config: AppConfig,
        tmp_path: Path,
    ) -> None:
        window, _, _ = _build_window(qtbot, db_connection, test_config, tmp_path)
        page = window._knowledge_page
        window._navigate_to("knowledge")

        assert int(page._articles_kpi._value.text()) >= 12
        assert int(page._categories_kpi._value.text()) == 6
        assert page._offline_badge.text() == "Offline Ready"
        assert page._related_grid.count() >= 1

        page._search_input.setText("zzzz_no_match_999")
        assert page.visible_articles == []
        assert page._empty_state.isVisibleTo(page)

        page._empty_state.action_requested.emit()
        assert len(page.visible_articles) >= 12

    def test_ai_all_my_chats_filter_and_clear_confirmation(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        test_config: AppConfig,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        window, services, actor = _build_window(qtbot, db_connection, test_config, tmp_path)
        ent_a = services.enterprises.create_enterprise(actor, code="SEA", name="Stage E Alpha")
        ent_b = services.enterprises.create_enterprise(actor, code="SEB", name="Stage E Beta")
        acct = services.financials.create_account(
            actor, enterprise_id=ent_a.id, name="Cash", account_type=AccountType.CASH
        )
        services.financials.record_transaction(
            actor,
            enterprise_id=ent_a.id,
            account_id=acct.id,
            tx_type=TransactionType.INCOME,
            amount="1500.00",
            occurred_on="2026-12-01",
        )
        page = window._ai_page
        page.refresh()
        window._navigate_to("ai")

        # Send a message in Enterprise A.
        idx_a = page._enterprise_combo.findData(ent_a.id)
        page._enterprise_combo.setCurrentIndex(idx_a)
        idx_scope = page._scope_combo.findData(AiContextScope.FINANCIAL_SUMMARY.value)
        page._scope_combo.setCurrentIndex(idx_scope)
        page._prompt_input.setText("Alpha cash flow")
        QTest.mouseClick(page._send_btn, Qt.MouseButton.LeftButton)
        qtbot.waitUntil(lambda: page._send_btn.isEnabled(), timeout=5000)
        assert "1,500.00" in page._chat_view.toPlainText()

        # Switch to Enterprise B -> isolated history is empty.
        idx_b = page._enterprise_combo.findData(ent_b.id)
        page._enterprise_combo.setCurrentIndex(idx_b)
        assert page._history_list.count() == 0

        # Switch history filter to "All My Chats" -> discovers Alpha chat.
        idx_all = page._history_filter_combo.findData("all")
        page._history_filter_combo.setCurrentIndex(idx_all)
        assert page._history_list.count() == 1
        page._history_list.setCurrentRow(0)
        assert "1,500.00" in page._chat_view.toPlainText()

        # Cancel clear keeps messages intact.
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.No
        )
        QTest.mouseClick(page._clear_btn, Qt.MouseButton.LeftButton)
        assert "1,500.00" in page._chat_view.toPlainText()

        # Confirm clear removes messages.
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Yes
        )
        QTest.mouseClick(page._clear_btn, Qt.MouseButton.LeftButton)
        assert "Ready to assist offline" in page._chat_view.toPlainText()

    def test_documents_filters_inspector_and_archive_confirmation(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        test_config: AppConfig,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        window, services, actor = _build_window(qtbot, db_connection, test_config, tmp_path)
        ent = services.enterprises.create_enterprise(actor, code="DOCE", name="Docs Co")
        services.enterprises.attach_document(
            actor, ent.id, filename="agreement.pdf", content=b"%PDF-1.4 A", mime_type="application/pdf"
        )
        services.enterprises.attach_document(
            actor, ent.id, filename="ledger.csv", content=b"date,amount\n", mime_type="text/csv"
        )

        page = window._documents_page
        page.refresh()
        window._navigate_to("documents")

        assert page._table.rowCount() == 2
        assert page._total_kpi._value.text() == "2"
        assert page._encrypted_kpi._value.text() == "2 / 2"
        assert page._detail_badge.text() == "Encrypted at Rest"

        # Category filter narrows to PDF only.
        page._category_combo.setCurrentIndex(page._category_combo.findData("pdf"))
        assert page._table.rowCount() == 1
        assert page._table.item(0, 0).text() == "agreement.pdf"  # type: ignore[union-attr]
        assert page._table.item(0, 3).text() == "Yes"  # type: ignore[union-attr]

        # Cancel archive preserves document.
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.No
        )
        page._archive_selected()
        assert page._table.rowCount() == 1

        # Confirm archive removes document from active list.
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Yes
        )
        page._archive_selected()
        assert page._table.rowCount() == 0

    def test_admin_diagnostics_backups_audit_roles_and_rbac(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        test_config: AppConfig,
        tmp_path: Path,
    ) -> None:
        window, services, actor = _build_window(qtbot, db_connection, test_config, tmp_path)
        services.enterprises.create_enterprise(actor, code="SEC-1", name="Private Farm Name")
        services.backups.create_backup(note="Stage E test backup")

        page = window._admin_page
        page.refresh()
        window._navigate_to("admin")

        assert "schema_version" in page._diag_view.toPlainText()
        assert "Private Farm Name" not in page._diag_view.toPlainText()
        assert page._diag_integrity_kpi._value.text() == "Healthy"
        assert page._backups_table.rowCount() == 1
        assert page._audit_table.rowCount() >= 1
        assert page._users_table.rowCount() == 1
        assert page._roles_table.rowCount() >= 5

        # Ensure no password hashes leak into users table cells.
        for col in range(page._users_table.columnCount()):
            cell = page._users_table.item(0, col)
            txt = cell.text() if cell is not None else ""
            assert "$argon2" not in txt

        # Restricted actor without AUDIT_READ / USER_MANAGE sees permission banners.
        limited = AuthenticatedContext(
            session_id="s-lim",
            user_id=actor.user_id,
            username="viewer",
            display_name="Viewer",
            device_id=actor.device_id,
            roles=frozenset({Role.FIELD_OFFICER}),
            permissions=frozenset({Permission.ENTERPRISE_READ}),
        )
        page.bind(services, limited)
        assert not page._audit_perm_banner.isHidden()
        assert not page._users_perm_banner.isHidden()
        assert page._audit_table.rowCount() == 0
        assert page._users_table.rowCount() == 0

    def test_settings_theme_key_rotation_confirmation_and_dark_mode(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        test_config: AppConfig,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        window, services, _ = _build_window(qtbot, db_connection, test_config, tmp_path)
        assert services.key_manager is not None
        initial_kid = services.key_manager.active_key_id

        page = window._settings_page
        window._navigate_to("settings")
        assert page._key_status_label.text() == initial_kid
        assert page._retained_label.text() == "1"
        assert str(tmp_path / "backups") in page._backup_dir_label.text()

        # Theme switch propagates to all Stage E pages.
        page._theme_combo.setCurrentIndex(page._theme_combo.findData(ThemeMode.DARK.value))
        assert window._theme.is_dark
        assert page._active_theme_badge.text() == "Dark Mode"

        # Cancel key rotation keeps active key untouched.
        monkeypatch.setattr(
            QMessageBox, "warning", lambda *a, **kw: QMessageBox.StandardButton.No
        )
        page._rotate_key()
        assert services.key_manager.active_key_id == initial_kid
        assert page._retained_label.text() == "1"

        # Accept key rotation creates new key and retains old one.
        monkeypatch.setattr(
            QMessageBox, "warning", lambda *a, **kw: QMessageBox.StandardButton.Yes
        )
        monkeypatch.setattr(
            QMessageBox, "information", lambda *a, **kw: QMessageBox.StandardButton.Ok
        )
        monkeypatch.setattr(RecoveryKeyDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
        page._rotate_key()
        assert services.key_manager.active_key_id != initial_kid
        assert page._retained_label.text() == "2"

        # Smoke-test Light/Dark apply_theme across all 5 Stage E pages.
        for palette in (DARK_PALETTE, LIGHT_PALETTE):
            window._knowledge_page.apply_theme(palette)
            window._ai_page.apply_theme(palette)
            window._documents_page.apply_theme(palette)
            window._admin_page.apply_theme(palette)
            window._settings_page.apply_theme(palette)

    def test_settings_backup_directory_long_path_elides_and_copies(
        self,
        qtbot: QtBot,
        db_connection: sqlite3.Connection,
        test_config: AppConfig,
        tmp_path: Path,
    ) -> None:
        from PySide6.QtWidgets import QApplication, QLabel, QScrollArea

        window, services, _ = _build_window(qtbot, db_connection, test_config, tmp_path)
        page = window._settings_page
        window._navigate_to("settings")

        # Record baseline horizontal scrollbar range with a short path first.
        scrolls = page.findChildren(QScrollArea)
        assert scrolls
        scroll = scrolls[0]
        window.resize(1024, 660)
        window.show()
        qtbot.wait(50)
        baseline_hbar_max = scroll.horizontalScrollBar().maximum()

        # Simulate a deeply nested unbroken Windows path far wider than the card.
        long_path = (
            r"C:\Users\example\.gemini\antigravity\brain\18e86b68-1313-4cc4-9359-0e878c1da854"
            r"\scratch\release_validation_deep_directory\upgrade_db_appdata\GramCred\backups"
        )
        page._backup_dir_label.setText(long_path)
        page._copy_backup_dir_btn.setEnabled(True)

        assert page._backup_dir_label.text() == long_path
        assert page._backup_dir_label.toolTip() == long_path
        assert page._backup_dir_label.accessibleName() == "Backup directory"
        assert page._backup_dir_label.accessibleDescription() == long_path
        assert page._backup_dir_label.minimumSizeHint().width() == 0

        for width, height in ((1024, 660), (1280, 800), (1440, 900)):
            window.resize(width, height)
            window.show()
            qtbot.wait(50)

            lbl = page._backup_dir_label
            copy_btn = page._copy_backup_dir_btn
            card = lbl.parentWidget()
            assert card is not None

            # Row label "Backup Directory" must stay visible (never squashed to width 0).
            row_labels = [c for c in card.findChildren(QLabel) if c.text() == "Backup Directory"]
            assert len(row_labels) == 1
            assert row_labels[0].width() > 0

            # Neither path nor Copy button may clip past the card contents edge.
            assert lbl.geometry().right() <= card.contentsRect().right()
            assert copy_btn.geometry().right() <= card.contentsRect().right()

            # Long path must never introduce or widen a horizontal scrollbar.
            if width == 1024:
                assert scroll.horizontalScrollBar().maximum() <= baseline_hbar_max
            else:
                assert scroll.horizontalScrollBar().maximum() == 0

            shown = lbl.elided_text()
            if lbl.fontMetrics().horizontalAdvance(long_path) > lbl.contentsRect().width():
                assert "…" in shown or "..." in shown
                assert shown.endswith("backups")

        # Copy button copies full un-elided path cleanly.
        copy_btn = page._copy_backup_dir_btn
        assert copy_btn.isEnabled()
        assert copy_btn.accessibleName() == "Copy backup directory path"
        copy_btn.click()
        cb = QApplication.clipboard()
        assert cb is not None
        assert cb.text() == long_path
        assert copy_btn.text() == "Copied"

        # Theme switches keep icon and label intact in both palettes.
        for palette in (DARK_PALETTE, LIGHT_PALETTE):
            page.apply_theme(palette)
            assert page._backup_dir_label.text() == long_path
            assert not page._copy_backup_dir_btn.icon().isNull()

        # Unbound state disables Copy and clears full-path tooltip.
        page._services = None
        page.refresh()
        assert page._backup_dir_label.text() == "-"
        assert page._backup_dir_label.toolTip() == ""
        assert not page._copy_backup_dir_btn.isEnabled()
        assert page._copy_backup_dir_btn.text() == "Copy"

        # Restore services cleanly so teardown remains consistent.
        page._services = services

