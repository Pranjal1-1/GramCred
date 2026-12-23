"""GramCred application bootstrap.

Initializes configuration, logging, database, and the PySide6
application with the main window. This is the composition root
where all dependencies are wired together.
"""

from __future__ import annotations

import sys

import structlog
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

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

        # ── 2. Logging ──
        from gramcred.infrastructure.logging import setup_logging

        logger = setup_logging(config)
        logger.info(
            "app.starting",
            app=__app_name__,
            version=__version__,
            data_dir=str(config.data_dir),
        )

        # ── 3. QApplication ──
        # Enable high-DPI scaling (important for Windows)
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

        # ── 4. Database ──
        from gramcred.infrastructure.database.engine import (
            check_integrity,
            close_engine,
            create_engine,
            initialize_schema,
        )

        db_conn = create_engine(
            db_path=config.db_path,
            wal_mode=config.database.wal_mode,
            busy_timeout_ms=config.database.busy_timeout_ms,
        )
        try:
            initialize_schema(db_conn)
            integrity = check_integrity(db_conn)
            if not integrity.ok:
                logger.warning(
                    "database.integrity_warning",
                    messages=integrity.integrity_messages,
                    fk_violations=integrity.foreign_key_violations,
                )

            # ── 5. Theme Engine ──
            from gramcred.presentation.design_system.theme import ThemeEngine, ThemeMode

            theme_mode = ThemeMode(config.ui.theme)
            theme = ThemeEngine(mode=theme_mode)
            theme.apply_to_app(app)

            # ── 6. Main Window ──
            from gramcred.presentation.main_window import MainWindow

            window = MainWindow(config=config, theme=theme)
            window.set_database_status(
                integrity.ok,
                "" if integrity.ok else "Database integrity warning",
            )
            window.show()

            logger.info("app.ready")

            # ── 7. Event Loop ──
            exit_code = app.exec()
        finally:
            # ── 8. Shutdown ──
            close_engine(db_conn)

        logger.info("app.shutdown", exit_code=exit_code)

    except Exception:
        # Last-resort error handling — never show raw tracebacks to users
        log = structlog.get_logger("gramcred")
        log.exception("app.fatal_error")

        # Try to show a user-friendly error dialog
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
