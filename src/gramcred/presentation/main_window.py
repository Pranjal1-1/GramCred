"""GramCred main window — the application shell.

Assembles sidebar, top bar, content area, and status bar
into the main application window with keyboard shortcuts
and theme management.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog
from PySide6.QtCore import QSize
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gramcred.presentation.design_system.components.sidebar import Sidebar
from gramcred.presentation.design_system.components.status_bar import StatusBar
from gramcred.presentation.design_system.components.top_bar import TopBar
from gramcred.presentation.pages.admin import AdminPage
from gramcred.presentation.pages.ai_assistant import AiAssistantPage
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
    from gramcred.application.enterprise_service import EnterpriseService
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.infrastructure.config import AppConfig
    from gramcred.presentation.design_system.theme import ThemeEngine
    from gramcred.presentation.services import AppServices

logger = structlog.get_logger("gramcred.ui")


class PlaceholderPage(QWidget):
    """Temporary placeholder for pages not yet implemented."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        from gramcred.presentation.design_system.components.empty_state import EmptyState
        from gramcred.presentation.design_system.components.page_header import PageHeader
        from gramcred.presentation.design_system.tokens import SPACING

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)

        header = PageHeader(title=title, subtitle="Coming soon")
        layout.addWidget(header)

        empty = EmptyState(
            icon_char="\u2692",
            title=f"{title}",
            message="This section is under development and will be available in a future milestone.",
        )
        layout.addWidget(empty, 1)


class MainWindow(QMainWindow):
    """GramCred main application window.

    Layout:
    ┌──────────┬──────────────────────────────────┐
    │          │  TopBar                          │
    │  Sidebar ├──────────────────────────────────┤
    │          │  Content (QStackedWidget)         │
    │          │                                  │
    │          ├──────────────────────────────────┤
    │          │  StatusBar                       │
    └──────────┴──────────────────────────────────┘
    """

    # Page registry — maps nav keys to QStackedWidget indices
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

        self._configure_window()
        self._build_layout()
        self._register_pages()
        self._connect_signals()
        self._setup_shortcuts()

        # Apply theme
        self._theme.apply_to_app()
        self._on_theme_changed(self._theme.palette)

        logger.info("main_window.initialized")

    @property
    def current_page(self) -> str:
        """Key of the currently displayed page."""
        return self._current_page

    def _configure_window(self) -> None:
        """Set window properties."""
        self.setWindowTitle("GramCred — Financial Intelligence")
        self.setMinimumSize(QSize(960, 640))
        self.resize(
            self._config.ui.window_width,
            self._config.ui.window_height,
        )

    def _build_layout(self) -> None:
        """Build the main window layout."""
        # Central widget
        central = QWidget()
        central.setObjectName("CentralContent")
        self.setCentralWidget(central)

        # Outer layout: sidebar + right column
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Sidebar
        self._sidebar = Sidebar()
        outer.addWidget(self._sidebar)

        # Right column: top bar + content + status bar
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

    def _register_pages(self) -> None:
        """Register all available pages."""
        self._dashboard_page = DashboardPage()
        self._enterprises_page = EnterprisesPage(
            service=self._enterprise_service,
            actor=self._actor,
        )
        self._financials_page = FinancialsPage()
        self._forecasting_page = ForecastingPage()
        self._risk_page = RiskPage()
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
            "analytics": PlaceholderPage("Analytics"),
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

        # Show dashboard by default
        self._navigate_to("dashboard")

    def _connect_signals(self) -> None:
        """Wire up component signals."""
        self._sidebar.navigation_requested.connect(self._navigate_to)
        self._top_bar.theme_toggle_requested.connect(self._toggle_theme)
        self._top_bar.search_requested.connect(self._on_search_requested)
        self._dashboard_page.add_enterprise_requested.connect(
            lambda: self._navigate_to("enterprises")
        )
        self._theme.theme_changed.connect(self._on_theme_changed)

    def _setup_shortcuts(self) -> None:
        """Register keyboard shortcuts."""
        # Theme toggle: Ctrl+Shift+T
        theme_action = QAction("Toggle Theme", self)
        theme_action.setShortcut(QKeySequence("Ctrl+Shift+T"))
        theme_action.triggered.connect(self._toggle_theme)
        self.addAction(theme_action)

        # Search: Ctrl+K
        search_action = QAction("Search", self)
        search_action.setShortcut(QKeySequence("Ctrl+K"))
        search_action.triggered.connect(self._top_bar.search_requested.emit)
        self.addAction(search_action)

        # Quick nav: Ctrl+1 through Ctrl+9
        nav_keys = ["dashboard", "enterprises", "financials", "forecasting",
                     "risk", "analytics", "reports", "documents", "admin"]
        for i, key in enumerate(nav_keys[:9], 1):
            action = QAction(f"Nav {key}", self)
            action.setShortcut(QKeySequence(f"Ctrl+{i}"))
            action.triggered.connect(lambda checked=False, k=key: self._navigate_to(k))
            self.addAction(action)

    def _navigate_to(self, key: str) -> None:
        """Navigate to a page by key."""
        if key in self._page_indices:
            self._current_page = key
            self._content_stack.setCurrentIndex(self._page_indices[key])
            self._sidebar.set_active(key)
            self._top_bar.set_context(key.replace("_", " ").title())
            logger.info("navigation", page=key)

    def _on_search_requested(self) -> None:
        """Handle search trigger (global search arrives in a future stage)."""
        self._status_bar.set_message("Global search coming in a future release")
        logger.info("search.requested_placeholder")

    def set_database_status(self, ok: bool, message: str = "") -> None:
        """Update the database health indicator in the status bar."""
        self._status_bar.set_database_status(ok, message)

    def bind_services(self, services: AppServices, actor: AuthenticatedContext) -> None:
        """Attach authenticated live application services to all wired pages."""
        self._enterprise_service = services.enterprises
        self._actor = actor
        self._dashboard_page.bind(services, actor)
        self._enterprises_page.set_context(services.enterprises, actor)
        self._financials_page.bind(services, actor)
        self._forecasting_page.bind(services, actor)
        self._risk_page.bind(services, actor)
        self._reports_page.bind(services, actor)
        self._documents_page.bind(services, actor)
        self._knowledge_page.bind(services, actor)
        self._ai_page.bind(services, actor)
        self._admin_page.bind(services, actor)
        self._settings_page.bind(services, actor)

    def _toggle_theme(self) -> None:
        """Toggle between light and dark theme."""
        self._theme.toggle()
        logger.info("theme.toggled", mode=self._theme.mode.value)

    def _on_theme_changed(self, palette: object) -> None:
        """Handle theme change — update UI elements."""
        self._top_bar.set_theme_icon(self._theme.is_dark)
