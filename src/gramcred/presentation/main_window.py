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

from gramcred.infrastructure.config import save_theme_preference
from gramcred.presentation.design_system.components.sidebar import (
    NAV_DISPLAY_TITLES,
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

if TYPE_CHECKING:
    from collections.abc import Callable

    from gramcred.application.enterprise_service import EnterpriseService
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.infrastructure.config import AppConfig
    from gramcred.presentation.design_system.theme import ThemeEngine
    from gramcred.presentation.services import AppServices

logger = structlog.get_logger("gramcred.ui")


class PlaceholderPage(QWidget):
    """Temporary placeholder for pages scheduled in a later redesign stage."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        from gramcred.presentation.design_system.components.empty_state import EmptyState
        from gramcred.presentation.design_system.components.page_header import PageHeader
        from gramcred.presentation.design_system.tokens import SPACING

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)

        header = PageHeader(title=title, subtitle="Scheduled for Stage D redesign")
        layout.addWidget(header)

        empty = EmptyState(
            icon_char="analytics",
            title=title,
            message="This workspace is scheduled for implementation in the upcoming Analytics & Reports stage.",
        )
        layout.addWidget(empty, 1)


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
        self._page_indices = {}
        self._current_page = "dashboard"
        self._dirty_pages: set[str] = set()
        self._vault_flush_callback: Callable[[], bool] | None = None
        self._db_executor = DbExecutor(parent=self)
        self._task_runner = TaskRunner(parent=self)
        self._event_bus = AppEventBus(parent=self)

        self._configure_window()
        self._build_layout()
        self._register_pages()
        self._connect_signals()
        self._setup_shortcuts()

        # Apply theme globally and propagate to custom widgets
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
            icon = svg_icon("brand", "#0B6E8C", size=32)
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

        pages: dict[str, QWidget] = {
            "dashboard": self._dashboard_page,
            "enterprises": self._enterprises_page,
            "financials": self._financials_page,
            "forecasting": self._forecasting_page,
            "risk": self._risk_page,
            "analytics": self._analytics_page,
            "reports": self._reports_page,
            "documents": self._documents_page,
            "knowledge": self._knowledge_page,
            "ai": self._ai_page,
            "admin": self._admin_page,
            "settings": self._settings_page,
        }

        for key, page in pages.items():
            idx = self._content_stack.addWidget(page)
            self._page_indices[key] = idx

        self._navigate_to("dashboard")

    def _connect_signals(self) -> None:
        self._sidebar.navigation_requested.connect(self._navigate_to)
        self._top_bar.theme_toggle_requested.connect(self._toggle_theme)
        self._top_bar.search_requested.connect(self._on_search_requested)
        self._dashboard_page.add_enterprise_requested.connect(
            lambda: self._navigate_to("enterprises")
        )
        self._theme.theme_changed.connect(self._on_theme_changed)
        self._theme.theme_changed.connect(self._persist_theme_preference)
        self._event_bus.subscribe(AppEvent, self._on_app_event, owner=self)

    def _on_app_event(self, event: AppEvent) -> None:
        affected = EVENT_PAGE_INVALIDATIONS.get(type(event), frozenset())
        for key in affected:
            if key != self._current_page:
                self._dirty_pages.add(key)

    def _refresh_page_if_dirty(self, key: str) -> None:
        if key not in self._dirty_pages:
            return
        self._dirty_pages.discard(key)
        page_map: dict[str, object] = {
            "dashboard": self._dashboard_page,
            "enterprises": self._enterprises_page,
            "financials": self._financials_page,
            "forecasting": self._forecasting_page,
            "risk": self._risk_page,
            "analytics": self._analytics_page,
            "reports": self._reports_page,
            "documents": self._documents_page,
            "admin": self._admin_page,
            "settings": self._settings_page,
        }
        target = page_map.get(key)
        refresh_fn = getattr(target, "refresh", None)
        if callable(refresh_fn):
            refresh_fn()

    def _setup_shortcuts(self) -> None:
        theme_action = QAction("Toggle Theme", self)
        theme_action.setShortcut(QKeySequence("Ctrl+Shift+T"))
        theme_action.triggered.connect(self._toggle_theme)
        self.addAction(theme_action)

        sidebar_action = QAction("Toggle Sidebar", self)
        sidebar_action.setShortcut(QKeySequence("Ctrl+B"))
        sidebar_action.triggered.connect(self._sidebar.toggle_collapsed)
        self.addAction(sidebar_action)

        search_action = QAction("Search", self)
        search_action.setShortcut(QKeySequence("Ctrl+K"))
        search_action.triggered.connect(self._top_bar.search_requested.emit)
        self.addAction(search_action)

        nav_keys = [
            "dashboard", "enterprises", "financials", "forecasting",
            "risk", "analytics", "reports", "documents", "admin",
        ]
        for i, key in enumerate(nav_keys[:9], 1):
            action = QAction(f"Nav {key}", self)
            action.setShortcut(QKeySequence(f"Ctrl+{i}"))
            action.triggered.connect(lambda checked=False, k=key: self._navigate_to(k))
            self.addAction(action)

    def _navigate_to(self, key: str) -> None:
        if key in self._page_indices:
            self._current_page = key
            self._content_stack.setCurrentIndex(self._page_indices[key])
            self._sidebar.set_active(key)
            display_title = NAV_DISPLAY_TITLES.get(key, key.replace("_", " ").title())
            self._top_bar.set_context(display_title)
            self._refresh_page_if_dirty(key)
            logger.info("navigation", page=key)

    def _on_search_requested(self) -> None:
        self._status_bar.set_message("Global search coming in a future release")
        self.show_toast("Global search (Ctrl+K) is coming in a future release.", tone="info")
        logger.info("search.requested_placeholder")

    def set_database_status(self, ok: bool, message: str = "") -> None:
        self._status_bar.set_database_status(ok, message)

    def set_vault_flush_callback(self, callback: Callable[[], bool] | None) -> None:
        """Register a durable vault flush invoked on window close."""
        self._vault_flush_callback = callback

    def notify_vault_save_status(self, ok: bool, message: str) -> None:
        """Surface encrypted vault persistence status and failures clearly."""
        self._status_bar.set_database_status(ok, message)
        self._event_bus.publish(VaultStateChanged(ok=ok, message=message))
        if not ok:
            self.show_toast(message, tone="danger", duration_ms=6500)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        # Ordered safe shutdown: stop IO workers and drain DB lane BEFORE vault flush/close.
        self._task_runner.shutdown(timeout_ms=5000)
        self._db_executor.shutdown(timeout_ms=5000)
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
                    event.ignore()
                    return
        super().closeEvent(event)

    def _update_user_display(self, actor: AuthenticatedContext) -> None:
        role_label = next(iter(actor.roles)).value if actor.roles else "user"
        self._top_bar.set_user(actor.display_name or actor.username, role_label)

    def bind_services(self, services: AppServices, actor: AuthenticatedContext) -> None:
        """Attach authenticated live application services to all wired pages."""
        self._enterprise_service = services.enterprises
        self._actor = actor
        self._db_executor.attach_connection(services.conn)
        self._financials_page.set_event_bus(self._event_bus)
        self._ai_page.set_db_executor(self._db_executor)
        self._update_user_display(actor)
        self._dashboard_page.bind(services, actor)
        self._enterprises_page.set_context(services.enterprises, actor, app_services=services)
        self._financials_page.bind(services, actor)
        self._forecasting_page.bind(services, actor)
        self._risk_page.bind(services, actor)
        self._analytics_page.bind(services, actor)
        self._reports_page.bind(services, actor)
        self._documents_page.bind(services, actor)
        self._knowledge_page.bind(services, actor)
        self._ai_page.bind(services, actor)
        self._admin_page.bind(services, actor)
        self._settings_page.bind(services, actor)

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
        self._dashboard_page.apply_theme(palette)
        self._enterprises_page.apply_theme(palette)
        self._financials_page.apply_theme(palette)
        self._forecasting_page.apply_theme(palette)
        self._risk_page.apply_theme(palette)
        self._analytics_page.apply_theme(palette)
        self._reports_page.apply_theme(palette)
        self._documents_page.apply_theme(palette)
        self._knowledge_page.apply_theme(palette)
        self._ai_page.apply_theme(palette)
        self._admin_page.apply_theme(palette)
        self._settings_page.apply_theme(palette)
