"""GramCred application bootstrap (encrypted-at-rest startup flow).

Initializes configuration, redacted structured logging, OS-protected keyring
(Windows DPAPI + Recovery Key), optional legacy plaintext migration, encrypted
SQLite vault, authentication dialog, and the PySide6 main window.
"""

from __future__ import annotations

import sys

import structlog
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from gramcred import __app_name__, __version__


def main() -> int:
    """Application entry point.

    Returns:
        Exit code (0 = success).
    """
    exit_code = 1

    try:
        # ── 1. Configuration ──
        from gramcred.infrastructure.config import load_config

        config = load_config()

        # ── 2. Redacted Structured Logging ──
        from gramcred.infrastructure.logging import setup_logging

        logger = setup_logging(config)
        logger.info(
            "app.starting",
            app=__app_name__,
            version=__version__,
            data_dir=str(config.data_dir),
        )

        # ── 3. QApplication ──
        existing_app = QApplication.instance()
        if isinstance(existing_app, QApplication):
            app = existing_app
        else:
            QApplication.setHighDpiScaleFactorRoundingPolicy(
                Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
            )
            app = QApplication(sys.argv)
        app.setApplicationName(__app_name__)
        app.setApplicationVersion(__version__)
        app.setOrganizationName("GramCred")

        # ── 4. Theme Engine (applied before onboarding dialogs) ──
        from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode

        theme = ThemeEngine(mode=ThemeMode(config.ui.theme))
        theme.apply_to_app(app)

        # ── 5. Key Hierarchy & Recovery Key Onboarding ──
        from gramcred.infrastructure.security import (
            KeyManager,
            create_secret_store,
            generate_recovery_key,
        )
        from gramcred.presentation.pages.auth_dialogs import LoginDialog, RecoveryKeyDialog

        secret_store = create_secret_store(config.data_dir)
        key_manager = KeyManager(config.data_dir / "keys", secret_store)
        if not key_manager.is_initialized:
            candidate_recovery_key = generate_recovery_key()
            rec_dialog = RecoveryKeyDialog(candidate_recovery_key, palette=theme.palette)
            if rec_dialog.exec() != QDialog.DialogCode.Accepted:
                logger.info("app.onboarding_cancelled")
                return 0
            key_manager.initialize(recovery_key=candidate_recovery_key)

        # ── 6. Opt-In Legacy Plaintext Migration & Recovery ──
        from gramcred.infrastructure.database.encrypted_vault import (
            EncryptedDatabaseVault,
            migrate_plaintext_database,
            recover_interrupted_migration,
        )

        encrypted_db_path = config.data_dir / f"{config.database.filename}.enc"
        plaintext_db_path = config.db_path
        recover_interrupted_migration(plaintext_db_path, encrypted_db_path, key_manager)

        if plaintext_db_path.is_file() and not encrypted_db_path.is_file():
            reply = QMessageBox.question(
                None,
                "GramCred — Encrypt Existing Database",
                "An unencrypted local database was detected.\n\n"
                "Migrate it to AES-256-GCM encrypted storage now?\n"
                "(An encrypted safety backup and .legacy.bak copy are kept.)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                logger.info("database.migration_declined")
                return 0
            migrate_plaintext_database(
                plaintext_db_path,
                encrypted_db_path,
                config.data_dir / "backups",
                key_manager,
            )

        # ── 7. Encrypted Database Vault ──
        from gramcred.infrastructure.database.engine import (
            check_integrity,
            initialize_schema,
        )
        from gramcred.presentation.bootstrap_flow import build_services_for_connection
        from gramcred.presentation.main_window import MainWindow

        vault = EncryptedDatabaseVault(encrypted_db_path, key_manager)
        db_conn = vault.open()
        try:
            initialize_schema(db_conn)
            integrity = check_integrity(db_conn)
            if not integrity.ok:
                logger.warning(
                    "database.integrity_warning",
                    messages=integrity.integrity_messages,
                    fk_violations=integrity.foreign_key_violations,
                )

            services, device_id = build_services_for_connection(
                db_conn,
                data_dir=config.data_dir,
                secret_store=secret_store,
                key_manager=key_manager,
            )

            # ── 8. Authentication / First-Run Owner Bootstrap ──
            bootstrap_mode = not services.auth.has_users()
            login_dialog = LoginDialog(
                services.auth,
                device_id,
                bootstrap_mode=bootstrap_mode,
                palette=theme.palette,
            )
            if (
                login_dialog.exec() != QDialog.DialogCode.Accepted
                or login_dialog.authenticated_context is None
            ):
                logger.info("auth.login_cancelled")
                return 0

            # ── 9. Main Window ──
            window = MainWindow(config=config, theme=theme)
            window.bind_services(services, login_dialog.authenticated_context)
            window.set_vault_flush_callback(vault.flush)
            vault.set_status_callback(window.notify_vault_save_status)
            window.set_database_status(
                integrity.ok,
                "" if integrity.ok else "Database integrity warning",
            )
            window.notify_vault_save_status(True, "AES-256-GCM vault opened")
            window.show()

            logger.info("app.ready", encrypted=True)
            exit_code = app.exec()
        finally:
            vault.close(save=True)

        logger.info("app.shutdown", exit_code=exit_code)

    except Exception:
        log = structlog.get_logger("gramcred")
        log.exception("app.fatal_error")
        try:
            if QApplication.instance() is None:
                _app = QApplication(sys.argv)
            QMessageBox.critical(
                None,
                "GramCred — Fatal Error",
                "An unexpected error occurred and the application must close.\n\n"
                "Please check the log files for details.\n"
                "If this problem persists, contact support.",
            )
        except Exception:
            pass
        exit_code = 1

    return exit_code
