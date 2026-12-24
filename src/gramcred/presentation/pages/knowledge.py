"""Offline Knowledge Center page.

Provides fully offline, searchable documentation with category navigation,
article listing, formatted reading view, and clickable related articles.
"""

from __future__ import annotations

import html
import re
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from gramcred.application.knowledge_service import KnowledgeService
from gramcred.domain.entities.knowledge import (
    CATEGORY_LABELS,
    KnowledgeArticle,
    KnowledgeCategory,
)
from gramcred.presentation.design_system.components.empty_state import EmptyState
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import StatusBadge
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    TYPOGRAPHY,
    ColorPalette,
)

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


def _inline_md_to_html(text: str) -> str:
    """Safely convert inline bold, italic, and code markdown spans to HTML."""
    escaped = html.escape(text)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"_([^_]+)_", r"<i>\1</i>", escaped)
    return escaped


def render_markdown_to_html(markdown_text: str) -> str:
    """Convert GramCred's offline article markdown subset to safe HTML."""
    lines = markdown_text.splitlines()
    out: list[str] = []
    in_ul = False
    in_ol = False

    def _close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    for raw in lines:
        line = raw.strip()
        if not line:
            _close_lists()
            continue
        if line.startswith("### "):
            _close_lists()
            out.append(f"<h3>{_inline_md_to_html(line[4:])}</h3>")
        elif line.startswith("## "):
            _close_lists()
            out.append(f"<h2>{_inline_md_to_html(line[3:])}</h2>")
        elif line.startswith("# "):
            _close_lists()
            out.append(f"<h1>{_inline_md_to_html(line[2:])}</h1>")
        elif line.startswith("- "):
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{_inline_md_to_html(line[2:])}</li>")
        elif re.match(r"^\d+\.\s+", line):
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            item_text = re.sub(r"^\d+\.\s+", "", line)
            out.append(f"<li>{_inline_md_to_html(item_text)}</li>")
        else:
            _close_lists()
            out.append(f"<p>{_inline_md_to_html(line)}</p>")

    _close_lists()
    return "\n".join(out)


class KnowledgePage(QWidget):
    """Searchable offline Knowledge Center with categories and reading view."""

    def __init__(
        self,
        service: KnowledgeService | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service or KnowledgeService()
        self._selected_category: KnowledgeCategory | None = None
        self._articles: list[KnowledgeArticle] = []
        self._active_article: KnowledgeArticle | None = None
        self._palette: ColorPalette = LIGHT_PALETTE
        self._setup_ui()
        self._populate_categories()
        self._refresh_articles()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Re-render theme-reactive HTML, empty state, and badges."""
        self._palette = palette
        self._empty_state.apply_theme(palette)
        if self._active_article is not None:
            self._display_article(self._active_article)

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        """Bind live application services (Knowledge Center works even without binding)."""
        del actor  # Knowledge Center documentation is readable offline by all roles.
        self._service = services.knowledge
        self._populate_categories()
        self._refresh_articles()

    @property
    def current_article(self) -> KnowledgeArticle | None:
        """Currently displayed article, if any."""
        return self._active_article

    @property
    def visible_articles(self) -> list[KnowledgeArticle]:
        """Articles currently listed after search/category filtering."""
        return list(self._articles)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        header = PageHeader(
            title="Knowledge Center",
            subtitle="Offline guides for financials, forecasting, risk, enterprises, and troubleshooting",
        )
        self._offline_badge = StatusBadge("Offline Ready", tone="success")
        header.add_action(self._offline_badge)
        layout.addWidget(header)

        # Search bar
        search_row = QHBoxLayout()
        search_row.setSpacing(SPACING.sm)
        self._search_input = QLineEdit()
        self._search_input.setObjectName("KnowledgeSearchInput")
        self._search_input.setPlaceholderText(
            "Search offline articles (e.g., reversal, CSV, MAE, risk, backup, Recovery Key)..."
        )
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(self._refresh_articles)
        search_row.addWidget(self._search_input, 1)

        self._clear_btn = QPushButton("Clear")
        self._clear_btn.setObjectName("SecondaryButton")
        self._clear_btn.clicked.connect(self._clear_filters)
        search_row.addWidget(self._clear_btn)
        layout.addLayout(search_row)

        self._result_summary = QLabel("")
        self._result_summary.setObjectName("MutedLabel")
        self._result_summary.setStyleSheet(f"font-size: {TYPOGRAPHY.size_xs}px;")
        layout.addWidget(self._result_summary)

        # Three-pane content splitter: Categories | Article List | Reading View
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Pane 1: Categories
        cat_panel = QFrame()
        cat_layout = QVBoxLayout(cat_panel)
        cat_layout.setContentsMargins(0, 0, SPACING.xs, 0)
        cat_layout.setSpacing(SPACING.xs)
        cat_title = QLabel("Categories")
        cat_title.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_sm}px; font-weight: {TYPOGRAPHY.weight_semibold};"
        )
        cat_layout.addWidget(cat_title)
        self._category_list = QListWidget()
        self._category_list.setObjectName("KnowledgeCategoryList")
        self._category_list.setMinimumWidth(224)
        self._category_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._category_list.setWordWrap(True)
        self._category_list.currentItemChanged.connect(self._on_category_changed)
        cat_layout.addWidget(self._category_list, 1)
        splitter.addWidget(cat_panel)

        # Pane 2: Article List
        list_panel = QFrame()
        list_layout = QVBoxLayout(list_panel)
        list_layout.setContentsMargins(SPACING.xs, 0, SPACING.xs, 0)
        list_layout.setSpacing(SPACING.xs)
        list_title = QLabel("Articles")
        list_title.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_sm}px; font-weight: {TYPOGRAPHY.weight_semibold};"
        )
        list_layout.addWidget(list_title)
        self._article_list = QListWidget()
        self._article_list.setObjectName("KnowledgeArticleList")
        self._article_list.setMinimumWidth(240)
        self._article_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._article_list.setWordWrap(True)
        self._article_list.currentRowChanged.connect(self._on_article_row_changed)
        list_layout.addWidget(self._article_list, 1)
        splitter.addWidget(list_panel)

        # Pane 3: Reading View + Related Links
        reader_panel = QFrame()
        reader_layout = QVBoxLayout(reader_panel)
        reader_layout.setContentsMargins(SPACING.xs, 0, 0, 0)
        reader_layout.setSpacing(SPACING.sm)

        self._empty_state = EmptyState(
            icon_char="\u2609",
            title="No matching articles",
            message="Try a different keyword or clear the category filter to browse all offline guides.",
        )
        reader_layout.addWidget(self._empty_state, 1)

        self._reader = QTextBrowser()
        self._reader.setObjectName("KnowledgeArticleReader")
        self._reader.setOpenExternalLinks(False)
        self._reader.setReadOnly(True)
        self._reader.setMinimumWidth(360)
        reader_layout.addWidget(self._reader, 1)

        self._related_container = QWidget()
        self._related_layout = QHBoxLayout(self._related_container)
        self._related_layout.setContentsMargins(0, 0, 0, 0)
        self._related_layout.setSpacing(SPACING.xs)
        reader_layout.addWidget(self._related_container)

        splitter.addWidget(reader_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        splitter.setStretchFactor(2, 4)
        layout.addWidget(splitter, 1)

    def _populate_categories(self) -> None:
        self._category_list.blockSignals(True)
        self._category_list.clear()

        total = self._service.total_articles()
        all_item = QListWidgetItem(f"All Topics ({total})")
        all_item.setData(Qt.ItemDataRole.UserRole, "")
        self._category_list.addItem(all_item)

        for cat, label, count in self._service.list_categories():
            item = QListWidgetItem(f"{label} ({count})")
            # Store plain string value (never raw StrEnum) for safe QVariant marshaling.
            item.setData(Qt.ItemDataRole.UserRole, cat.value)
            self._category_list.addItem(item)

        self._category_list.setCurrentRow(0)
        self._category_list.blockSignals(False)

    def _clear_filters(self) -> None:
        self._search_input.clear()
        self._selected_category = None
        self._category_list.setCurrentRow(0)
        self._refresh_articles()

    def _on_category_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        if current is None:
            return
        raw = str(current.data(Qt.ItemDataRole.UserRole) or "")
        self._selected_category = KnowledgeCategory(raw) if raw else None
        self._refresh_articles()

    def _refresh_articles(self) -> None:
        query = self._search_input.text()
        self._articles = self._service.search_articles(
            query,
            category=self._selected_category,
        )
        cat_label = (
            CATEGORY_LABELS[self._selected_category]
            if self._selected_category is not None
            else "All Topics"
        )
        self._result_summary.setText(
            f"Showing {len(self._articles)} article(s) in {cat_label} — stored locally for offline use"
        )

        self._article_list.blockSignals(True)
        self._article_list.clear()
        for article in self._articles:
            cat_name = CATEGORY_LABELS[article.category]
            item = QListWidgetItem(f"{article.title}\n{cat_name}")
            item.setToolTip(article.summary)
            item.setData(Qt.ItemDataRole.UserRole, article.id)
            self._article_list.addItem(item)
        self._article_list.blockSignals(False)

        if not self._articles:
            self._active_article = None
            self._reader.hide()
            self._related_container.hide()
            self._empty_state.show()
            self._clear_related_buttons()
            return

        self._empty_state.hide()
        self._reader.show()
        self._article_list.setCurrentRow(0)
        self._display_article(self._articles[0])

    def _on_article_row_changed(self, row: int) -> None:
        if 0 <= row < len(self._articles):
            self._display_article(self._articles[row])

    def open_article_by_id(self, article_id: str) -> bool:
        """Open a specific article by ID (used by related links and tests)."""
        article = self._service.get_article(article_id)
        if article is None:
            return False
        self._selected_category = None
        self._search_input.blockSignals(True)
        self._search_input.clear()
        self._search_input.blockSignals(False)
        self._category_list.blockSignals(True)
        self._category_list.setCurrentRow(0)
        self._category_list.blockSignals(False)
        self._refresh_articles()
        for idx, candidate in enumerate(self._articles):
            if candidate.id == article_id:
                self._article_list.setCurrentRow(idx)
                self._display_article(candidate)
                return True
        return False

    def _display_article(self, article: KnowledgeArticle) -> None:
        self._active_article = article
        p = self._palette
        cat_label = html.escape(CATEGORY_LABELS[article.category])
        tags_html = " ".join(
            f"<span style='background: {p.primary_subtle.hex()}; color: {p.primary.hex()}; "
            f"padding: 2px 6px; border-radius: 4px; font-size: 11px;'>"
            f"{html.escape(tag)}</span>"
            for tag in article.tags
        )
        body_html = render_markdown_to_html(article.body_markdown)
        doc_html = f"""
        <div style="font-family: {TYPOGRAPHY.family}; font-size: {TYPOGRAPHY.size_base}px; line-height: 1.55; color: {p.text_primary.hex()};">
            <p style="font-size: 11px; color: {p.primary.hex()}; font-weight: 600; margin-bottom: 4px;">
                {cat_label} &bull; Offline Guide &bull; Updated {html.escape(article.updated_on)}
            </p>
            <h1 style="margin-top: 2px; margin-bottom: 6px; font-size: 20px; color: {p.text_primary.hex()};">
                {html.escape(article.title)}
            </h1>
            <p style="color: {p.text_secondary.hex()}; margin-top: 0; margin-bottom: 12px;">
                <i>{html.escape(article.summary)}</i>
            </p>
            <hr style="border: none; border-top: 1px solid {p.border_subtle.hex()}; margin-bottom: 12px;" />
            {body_html}
            <hr style="border: none; border-top: 1px solid {p.border_subtle.hex()}; margin-top: 16px;" />
            <p style="font-size: 11px; color: {p.text_secondary.hex()};"><b>Tags:</b> {tags_html}</p>
        </div>
        """
        self._reader.setHtml(doc_html)
        self._populate_related_buttons(article)

    def _clear_related_buttons(self) -> None:
        while self._related_layout.count():
            child = self._related_layout.takeAt(0)
            if child is None:
                continue
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()

    def _populate_related_buttons(self, article: KnowledgeArticle) -> None:
        self._clear_related_buttons()
        related = self._service.get_related_articles(article)
        if not related:
            self._related_container.hide()
            return
        label = QLabel("Related:")
        label.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_xs}px; font-weight: {TYPOGRAPHY.weight_semibold};"
        )
        self._related_layout.addWidget(label)
        for rel in related:
            short = rel.title if len(rel.title) <= 28 else rel.title[:26].rstrip() + "…"
            btn = QPushButton(short)
            btn.setObjectName("ChipButton")
            btn.setToolTip(rel.title)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, rid=rel.id: self.open_article_by_id(rid))
            self._related_layout.addWidget(btn)
        self._related_layout.addStretch()
        self._related_container.show()
