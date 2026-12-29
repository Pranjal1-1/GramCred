"""GramCred main window — Calm Precision Fintech application shell.

Assembles the grouped collapsible sidebar, breadcrumb + user-chip top bar,
stacked page workspace, status bar, and non-blocking toast notifications.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog
from PySide6.QtCore import QSize
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence, QResizeEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gramcred import __app_name__, __version__
from gramcred.infrastructure.config import save_theme_preference
from gramcred.presentation.design_system.components.sidebar import (
    NAV_DISPLAY_TITLES,
    NAV_SHORTCUTS,
    Sidebar,
)
from gramcred.presentation.design_system.components.status_bar import StatusBar
from gramcred.presentation.design_system.components.top_bar import TopBar
from gramcred.presentation.design_system.components.widgets import ToastNotification
from gramcred.presentation.design_system.db_executor import DbExecutor
from gramcred.presentation.design_system.event_bus import (
    EVENT_PAGE_INVALIDATIONS,
    AppEvent,
    AppEventBus,
    VaultStateChanged,
)
from gramcred.presentation.design_system.task_runner import TaskRunner
from gramcred.presentation.pages.admin import AdminPage
from gramcred.presentation.pages.ai_assistant import AiAssistantPage
from gramcred.presentation.pages.analytics import AnalyticsPage
from gramcred.presentation.pages.dashboard import DashboardPage
from gramcred.presentation.pages.documents import DocumentsPage
from gramcred.presentation.pages.enterprises import EnterprisesPage
from gramcred.presentation.pages.financials import FinancialsPage
from gramcred.presentation.pages.forecasting import ForecastingPage
from gramcred.presentation.pages.knowledge import KnowledgePage
from gramcred.presentation.pages.reports import ReportsPage
from gramcred.presentation.pages.risk import RiskPage
from gramcred.presentation.pages.settings import SettingsPage
from gramcred.presentation.shell_router import PageRegistry, PageSpec

if TYPE_CHECKING:
    from collections.abc import Callable

    from gramcred.application.enterprise_service import EnterpriseService
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.infrastructure.config import AppConfig
    from gramcred.presentation.design_system.theme import ThemeEngine
    from gramcred.presentation.services import AppServices

logger = structlog.get_logger("gramcred.ui")


class MainWindow(QMainWindow):
    """GramCred main application window."""

    _page_indices: dict[str, int]

    def __init__(
        self,
        config: AppConfig,
        theme: ThemeEngine,
        *,
        enterprise_service: EnterpriseService | None = None,
        actor: AuthenticatedContext | None = None,
    ) -> None:
        super().__init__()
        self._config = config
        self._theme = theme
        self._enterprise_service = enterprise_service
        self._actor = actor
        self._services: AppServices | None = None
        self._page_indices = {}
        self._current_page = "dashboard"
        self._vault_flush_callback: Callable[[], bool] | None = None
        self._db_executor = DbExecutor(parent=self)
        self._task_runner = TaskRunner(parent=self)
        self._event_bus = AppEventBus(parent=self)

        self._configure_window()
        self._build_layout()
        self._router = PageRegistry(self._content_stack, initial_palette=self._theme.palette)
        self._register_pages()
        self._connect_signals()
        self._setup_shortcuts()

        # Apply theme globally and propagate to shell + active page (hidden pages defer).
        self._theme.apply_to_app()
        self._on_theme_changed(self._theme.palette)

        if actor is not None:
            self._update_user_display(actor)

        logger.info("main_window.initialized")

    @property
    def current_page(self) -> str:
        return self._current_page

    def show_toast(self, message: str, *, tone: str = "info", duration_ms: int = 3800) -> None:
        """Display a non-blocking notification anchored to the bottom-right corner."""
        self._toast.show_message(
            message,
            tone=tone,
            duration_ms=duration_ms,
            on_reposition=self._position_toast,
        )

    def _position_toast(self) -> None:
        margin_x = 20
        margin_y = 40
        x = max(margin_x, self.width() - self._toast.width() - margin_x)
        y = max(margin_y, self.height() - self._toast.height() - margin_y)
        self._toast.move(x, y)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._toast.isVisible():
            self._position_toast()

    def _configure_window(self) -> None:
        import sys
        from pathlib import Path

        from PySide6.QtGui import QIcon

        from gramcred.presentation.design_system.icons import svg_icon

        self.setWindowTitle("GramCred — Financial Intelligence")
        self.setMinimumSize(QSize(1024, 660))
        self.resize(
            self._config.ui.window_width,
            self._config.ui.window_height,
        )
        # Prefer bundled .ico when packaged with PyInstaller; fallback to crisp SVG icon.
        ico_candidates: list[Path] = []
        meipass = getattr(sys, "_MEIPASS", None)
        if isinstance(meipass, str):
            ico_candidates.append(Path(meipass) / "assets" / "gramcred.ico")
        ico_candidates.append(Path(__file__).resolve().parents[3] / "packaging" / "assets" / "gramcred.ico")
        icon = next((QIcon(str(p)) for p in ico_candidates if p.is_file()), None)
        if icon is None or icon.isNull():
            icon = svg_icon("brand", self._theme.palette.primary.hex(), size=32)
        self.setWindowIcon(icon)

    def _build_layout(self) -> None:
        central = QWidget()
        central.setObjectName("CentralContent")
        self.setCentralWidget(central)

        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._sidebar = Sidebar()
        outer.addWidget(self._sidebar)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)

        self._top_bar = TopBar()
        right.addWidget(self._top_bar)

        self._content_stack = QStackedWidget()
        self._content_stack.setObjectName("ContentStack")
        right.addWidget(self._content_stack, 1)

        self._status_bar = StatusBar()
        self._status_bar.bind_event_bus(self._event_bus, owner=self._status_bar)
        right.addWidget(self._status_bar)

        outer.addLayout(right, 1)

        self._toast = ToastNotification(self)

    def _register_pages(self) -> None:
        self._dashboard_page = DashboardPage()
        self._enterprises_page = EnterprisesPage(
            service=self._enterprise_service,
            actor=self._actor,
        )
        self._financials_page = FinancialsPage()
        self._forecasting_page = ForecastingPage()
        self._risk_page = RiskPage()
        self._analytics_page = AnalyticsPage()
        self._reports_page = ReportsPage()
        self._documents_page = DocumentsPage()
        self._knowledge_page = KnowledgePage()
        self._ai_page = AiAssistantPage()
        self._admin_page = AdminPage()
        self._settings_page = SettingsPage(theme=self._theme)

        specs: list[PageSpec] = [
            PageSpec(
                key="dashboard",
                widget=self._dashboard_page,
                bind_fn=lambda: self._bind_page(lambda s, a: self._dashboard_page.bind(s, a)),
                refresh_fn=self._dashboard_page.refresh,
                theme_fn=self._dashboard_page.apply_theme,
                eager_bind=True,
            ),
            PageSpec(
                key="enterprises",
                widget=self._enterprises_page,
                bind_fn=lambda: self._bind_page(
                    lambda s, a: self._enterprises_page.set_context(
                        s.enterprises, a, app_services=s
                    )
                ),
                refresh_fn=self._enterprises_page.refresh,
                theme_fn=self._enterprises_page.apply_theme,
            ),
            PageSpec(
                key="financials",
                widget=self._financials_page,
                bind_fn=lambda: self._bind_page(lambda s, a: self._financials_page.bind(s, a)),
                refresh_fn=self._financials_page.refresh,
                theme_fn=self._financials_page.apply_theme,
            ),
            PageSpec(
                key="forecasting",
                widget=self._forecasting_page,
                bind_fn=lambda: self._bind_page(lambda s, a: self._forecasting_page.bind(s, a)),
                refresh_fn=self._forecasting_page.refresh,
                theme_fn=self._forecasting_page.apply_theme,
            ),
            PageSpec(
                key="risk",
                widget=self._risk_page,
                bind_fn=lambda: self._bind_page(lambda s, a: self._risk_page.bind(s, a)),
                refresh_fn=self._risk_page.refresh,
                theme_fn=self._risk_page.apply_theme,
            ),
            PageSpec(
                key="analytics",
                widget=self._analytics_page,
                bind_fn=lambda: self._bind_page(lambda s, a: self._analytics_page.bind(s, a)),
                refresh_fn=self._analytics_page.refresh,
                theme_fn=self._analytics_page.apply_theme,
            ),
            PageSpec(
                key="reports",
                widget=self._reports_page,
                bind_fn=lambda: self._bind_page(lambda s, a: self._reports_page.bind(s, a)),
                refresh_fn=self._reports_page.refresh,
                theme_fn=self._reports_page.apply_theme,
            ),
            PageSpec(
                key="documents",
                widget=self._documents_page,
                bind_fn=lambda: self._bind_page(lambda s, a: self._documents_page.bind(s, a)),
                refresh_fn=self._documents_page.refresh,
                theme_fn=self._documents_page.apply_theme,
            ),
            PageSpec(
                key="knowledge",
                widget=self._knowledge_page,
                bind_fn=lambda: self._bind_page(lambda s, a: self._knowledge_page.bind(s, a)),
                theme_fn=self._knowledge_page.apply_theme,
            ),
            PageSpec(
                key="ai",
                widget=self._ai_page,
                bind_fn=lambda: self._bind_page(lambda s, a: self._ai_page.bind(s, a)),
                refresh_fn=self._ai_page.refresh,
                theme_fn=self._ai_page.apply_theme,
            ),
            PageSpec(
                key="admin",
                widget=self._admin_page,
                bind_fn=lambda: self._bind_page(lambda s, a: self._admin_page.bind(s, a)),
                refresh_fn=self._admin_page.refresh,
                theme_fn=self._admin_page.apply_theme,
            ),
            PageSpec(
                key="settings",
                widget=self._settings_page,
                bind_fn=lambda: self._bind_page(lambda s, a: self._settings_page.bind(s, a)),
                refresh_fn=self._settings_page.refresh,
                theme_fn=self._settings_page.apply_theme,
                eager_bind=True,
            ),
        ]

        for spec in specs:
            idx = self._router.register(spec)
            self._page_indices[spec.key] = idx

        self._navigate_to("dashboard")

    def _bind_page(self, callback: Callable[[AppServices, AuthenticatedContext], None]) -> None:
        if self._services is not None and self._actor is not None:
            callback(self._services, self._actor)

    def _connect_signals(self) -> None:
        self._sidebar.navigation_requested.connect(self._navigate_to)
        self._top_bar.theme_toggle_requested.connect(self._toggle_theme)
        self._top_bar.search_requested.connect(self._on_search_requested)
        self._top_bar.settings_requested.connect(lambda: self._navigate_to("settings"))
        self._top_bar.about_requested.connect(self._show_about_dialog)
        self._top_bar.exit_requested.connect(self.close)
        self._dashboard_page.add_enterprise_requested.connect(
            lambda: self._navigate_to("enterprises")
        )
        self._dashboard_page.navigate_requested.connect(self._navigate_to)
        self._enterprises_page.navigate_requested.connect(self._navigate_to)
        self._theme.theme_changed.connect(self._on_theme_changed)
        self._theme.theme_changed.connect(self._persist_theme_preference)
        self._event_bus.subscribe(AppEvent, self._on_app_event, owner=self)

    def _on_app_event(self, event: AppEvent) -> None:
        affected = EVENT_PAGE_INVALIDATIONS.get(type(event), frozenset())
        self._router.mark_dirty(affected)

    def _setup_shortcuts(self) -> None:
        theme_action = QAction("Toggle Theme", self)
        theme_action.setShortcut(QKeySequence("Ctrl+Shift+T"))
        theme_action.triggered.connect(self._toggle_theme)
        self.addAction(theme_action)

        sidebar_action = QAction("Toggle Sidebar", self)
        sidebar_action.setShortcut(QKeySequence("Ctrl+B"))
        sidebar_action.triggered.connect(self._sidebar.toggle_collapsed)
        self.addAction(sidebar_action)

        for key, shortcut in NAV_SHORTCUTS.items():
            action = QAction(NAV_DISPLAY_TITLES.get(key, key.title()), self)
            action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(lambda checked=False, k=key: self._navigate_to(k))
            self.addAction(action)

    def _navigate_to(self, key: str) -> None:
        navigated, error = self._router.activate(key)
        if not navigated:
            return
        self._current_page = key
        self._sidebar.set_active(key)
        display_title = NAV_DISPLAY_TITLES.get(key, key.replace("_", " ").title())
        self._top_bar.set_context(display_title)
        if error is not None:
            self.show_toast(
                f"Unable to load {display_title}: {error}",
                tone="danger",
                duration_ms=5500,
            )
        logger.info("navigation", page=key)

    def _on_search_requested(self) -> None:
        """Future CommandPalette hook (SH-02); never alters StatusBar health."""
        logger.debug("search.hook_invoked")

    def _show_about_dialog(self) -> None:
        QMessageBox.about(
            self,
            f"About {__app_name__}",
            f"<h3>{__app_name__} v{__version__}</h3>"
            "<p>Offline-first financial intelligence for Windows.</p>"
            "<p>Local data is protected at rest with AES-256-GCM authenticated encryption.</p>",
        )

    def set_database_status(self, ok: bool | None, message: str = "") -> None:
        self._status_bar.set_database_status(ok, message)

    def set_vault_flush_callback(self, callback: Callable[[], bool] | None) -> None:
        """Register a durable vault flush invoked on window close."""
        self._vault_flush_callback = callback

    def notify_vault_save_status(self, ok: bool, message: str) -> None:
        """Publish encrypted vault state independently of DB integrity status (SH-03)."""
        self._event_bus.publish(VaultStateChanged(ok=ok, message=message))
        if not ok:
            self.show_toast(message, tone="danger", duration_ms=6500)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        # Non-destructive drain BEFORE vault flush so executors stay resumable if
        # flush fails and the user chooses to keep GramCred open.
        self._task_runner.drain(timeout_ms=5000)
        self._db_executor.drain(timeout_ms=5000)
        if self._vault_flush_callback is not None:
            try:
                self._vault_flush_callback()
            except Exception as exc:
                reply = QMessageBox.warning(
                    self,
                    "Unable to Save Encrypted Database",
                    f"GramCred could not durably save your latest changes:\n{exc}\n\n"
                    "Keep GramCred open so you can free disk space or fix permissions?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if reply != QMessageBox.StandardButton.No:
                    self._db_executor.resume()
                    self._task_runner.resume()
                    event.ignore()
                    return
        self._task_runner.shutdown(timeout_ms=5000)
        self._db_executor.shutdown(timeout_ms=5000)
        super().closeEvent(event)

    def _update_user_display(self, actor: AuthenticatedContext) -> None:
        role_label = next(iter(actor.roles)).value if actor.roles else "user"
        self._top_bar.set_user(actor.display_name or actor.username, role_label)

    def bind_services(
        self,
        services: AppServices,
        actor: AuthenticatedContext,
        *,
        eager_bind: bool = False,
    ) -> None:
        """Attach authenticated services; binds dashboard/settings eagerly and others lazily."""
        self._services = services
        self._enterprise_service = services.enterprises
        self._actor = actor
        self._db_executor.attach_connection(services.conn)
        self._enterprises_page.set_event_bus(self._event_bus)
        self._financials_page.set_event_bus(self._event_bus)
        self._forecasting_page.set_db_executor(self._db_executor)
        self._forecasting_page.set_task_runner(self._task_runner)
        self._forecasting_page.set_event_bus(self._event_bus)
        self._risk_page.set_db_executor(self._db_executor)
        self._risk_page.set_task_runner(self._task_runner)
        self._risk_page.set_event_bus(self._event_bus)
        self._ai_page.set_db_executor(self._db_executor)
        self._update_user_display(actor)
        self._router.attach_context(eager_bind=eager_bind)

    def _toggle_theme(self) -> None:
        self._theme.toggle()
        logger.info("theme.toggled", mode=self._theme.mode.value)

    def _persist_theme_preference(self, _palette: object) -> None:
        try:
            save_theme_preference(self._config.data_dir, self._theme.mode.value)
        except OSError:
            logger.warning("theme.persist_failed")

    def _on_theme_changed(self, palette: object) -> None:
        from gramcred.presentation.design_system.tokens import ColorPalette

        assert isinstance(palette, ColorPalette)
        self._sidebar.apply_theme(palette)
        self._top_bar.apply_theme(palette)
        self._top_bar.set_theme_icon(self._theme.is_dark)
        self._status_bar.apply_theme(palette)
        self._toast.apply_theme(palette)
        self._router.apply_theme(palette)
