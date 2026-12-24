"""Offline Knowledge Center page — Calm Precision Fintech redesign.

Provides fully offline, searchable documentation with summary KPIs, category
navigation, article listing, formatted reading view, and non-truncating
related-article links.
"""

from __future__ import annotations

import html
import re
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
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
from gramcred.presentation.design_system.components.widgets import (
    KpiCard,
    SectionCard,
    StatusBadge,
)
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    SPACING,
    TYPOGRAPHY,
    ColorPalette,
)

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.services import AppServices


def _inline_md_to_html(text: str, palette: ColorPalette | None = None) -> str:
    """Safely convert inline bold, italic, and code markdown spans to HTML."""
    escaped = html.escape(text)
    if palette is not None:
        code_style = (
            f"background-color: {palette.surface_sunken.hex()}; "
            f"color: {palette.primary.hex()}; "
            f"font-family: {TYPOGRAPHY.family_mono}; "
            f"font-size: {TYPOGRAPHY.size_sm}px; "
            "padding: 1px 4px;"
        )
        escaped = re.sub(
            r"`([^`]+)`",
            lambda m: f"<code style='{code_style}'>{m.group(1)}</code>",
            escaped,
        )
    else:
        escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"_([^_]+)_", r"<i>\1</i>", escaped)
    return escaped


def render_markdown_to_html(
    markdown_text: str,
    *,
    palette: ColorPalette | None = None,
) -> str:
    """Convert GramCred's offline article markdown subset to safe HTML."""
    lines = markdown_text.splitlines()
    out: list[str] = []
    in_ul = False
    in_ol = False

    h1_style = f"color: {palette.text_primary.hex()}; margin-top: 10px; margin-bottom: 6px;" if palette else ""
    h2_style = (
        f"color: {palette.text_primary.hex()}; font-size: 15px; "
        "margin-top: 14px; margin-bottom: 4px;"
        if palette
        else ""
    )
    h3_style = (
        f"color: {palette.primary.hex()}; font-size: 13px; "
        "margin-top: 10px; margin-bottom: 3px;"
        if palette
        else ""
    )
    p_style = "margin-top: 4px; margin-bottom: 8px; line-height: 1.55;"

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
            out.append(f"<h3 style='{h3_style}'>{_inline_md_to_html(line[4:], palette)}</h3>")
        elif line.startswith("## "):
            _close_lists()
            out.append(f"<h2 style='{h2_style}'>{_inline_md_to_html(line[3:], palette)}</h2>")
        elif line.startswith("# "):
            _close_lists()
            out.append(f"<h1 style='{h1_style}'>{_inline_md_to_html(line[2:], palette)}</h1>")
        elif line.startswith("- "):
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul style='margin-top: 2px; margin-bottom: 8px;'>")
                in_ul = True
            out.append(
                f"<li style='margin-bottom: 3px;'>{_inline_md_to_html(line[2:], palette)}</li>"
            )
        elif re.match(r"^\d+\.\s+", line):
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol style='margin-top: 2px; margin-bottom: 8px;'>")
                in_ol = True
            item_text = re.sub(r"^\d+\.\s+", "", line)
            out.append(
                f"<li style='margin-bottom: 3px;'>{_inline_md_to_html(item_text, palette)}</li>"
            )
        else:
            _close_lists()
            out.append(f"<p style='{p_style}'>{_inline_md_to_html(line, palette)}</p>")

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
        """Re-render theme-reactive HTML, KPIs, empty state, and badges."""
        self._palette = palette
        for card in self._kpi_cards:
            card.apply_theme(palette)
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
            subtitle="Offline documentation covering financials, forecasting, risk, enterprises, and troubleshooting",
        )
        self._offline_badge = StatusBadge("Offline Ready", tone="success")
        header.add_action(self._offline_badge)
        layout.addWidget(header)

        # Compact knowledge overview KPI strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(SPACING.md)
        self._articles_kpi = KpiCard(
            "Bundled Guides",
            "0",
            hint="Stored locally with the app",
            icon_name="knowledge",
            accent_tone="primary",
        )
        self._categories_kpi = KpiCard(
            "Topic Categories",
            "0",
            hint="Structured documentation",
            icon_name="reports",
            accent_tone="info",
        )
        self._offline_kpi = KpiCard(
            "Offline Access",
            "Local Only",
            hint="Zero internet required",
            icon_name="shield_check",
            accent_tone="success",
        )
        self._kpi_cards = (self._articles_kpi, self._categories_kpi, self._offline_kpi)
        for card in self._kpi_cards:
            kpi_row.addWidget(card)
        layout.addLayout(kpi_row)

        # Search toolbar card
        search_card = QFrame()
        search_card.setObjectName("SectionCard")
        search_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        search_vbox = QVBoxLayout(search_card)
        search_vbox.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        search_vbox.setSpacing(SPACING.xs)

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
        search_vbox.addLayout(search_row)

        self._result_summary = QLabel("")
        self._result_summary.setObjectName("MutedLabel")
        self._result_summary.setStyleSheet(f"font-size: {TYPOGRAPHY.size_xs}px;")
        search_vbox.addWidget(self._result_summary)
        layout.addWidget(search_card)

        # Three-pane content splitter: Categories | Article List | Reading View
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Pane 1: Categories
        cat_card = SectionCard("Categories")
        cat_card.setMinimumWidth(248)
        self._category_list = QListWidget()
        self._category_list.setObjectName("KnowledgeCategoryList")
        self._category_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._category_list.setWordWrap(True)
        self._category_list.currentItemChanged.connect(self._on_category_changed)
        cat_card.body_layout.addWidget(self._category_list, 1)
        splitter.addWidget(cat_card)

        # Pane 2: Article List
        list_card = SectionCard("Articles")
        list_card.setMinimumWidth(260)
        self._article_list = QListWidget()
        self._article_list.setObjectName("KnowledgeArticleList")
        self._article_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._article_list.setWordWrap(True)
        self._article_list.currentRowChanged.connect(self._on_article_row_changed)
        list_card.body_layout.addWidget(self._article_list, 1)
        splitter.addWidget(list_card)

        # Pane 3: Reading View + Related Guides
        reader_card = SectionCard()
        reader_card.setMinimumWidth(400)

        self._empty_state = EmptyState(
            icon_char="knowledge",
            title="No matching articles",
            message="No offline guides matched your current search or category filter. Clear filters to browse all topics.",
            action_label="Reset Filters",
        )
        self._empty_state.action_requested.connect(self._clear_filters)
        reader_card.body_layout.addWidget(self._empty_state, 1)

        self._reader = QTextBrowser()
        self._reader.setObjectName("KnowledgeArticleReader")
        self._reader.setOpenExternalLinks(False)
        self._reader.setReadOnly(True)
        self._reader.setFrameShape(QFrame.Shape.NoFrame)
        reader_card.body_layout.addWidget(self._reader, 1)

        self._related_container = QFrame()
        self._related_container.setObjectName("RelatedGuidesBox")
        related_outer = QVBoxLayout(self._related_container)
        related_outer.setContentsMargins(0, SPACING.sm, 0, 0)
        related_outer.setSpacing(SPACING.xs)
        related_heading = QLabel("RELATED GUIDES")
        related_heading.setObjectName("MutedLabel")
        related_heading.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_xs}px; font-weight: {TYPOGRAPHY.weight_semibold};"
        )
        related_outer.addWidget(related_heading)

        self._related_grid = QGridLayout()
        self._related_grid.setContentsMargins(0, 0, 0, 0)
        self._related_grid.setHorizontalSpacing(SPACING.sm)
        self._related_grid.setVerticalSpacing(SPACING.xs)
        related_outer.addLayout(self._related_grid)
        reader_card.body_layout.addWidget(self._related_container)

        splitter.addWidget(reader_card)
        splitter.setSizes([255, 290, 560])
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        splitter.setStretchFactor(2, 4)
        layout.addWidget(splitter, 1)

    def _populate_categories(self) -> None:
        self._category_list.blockSignals(True)
        self._category_list.clear()

        total = self._service.total_articles()
        categories = self._service.list_categories()
        self._articles_kpi.set_value(str(total))
        self._categories_kpi.set_value(str(len(categories)))

        all_item = QListWidgetItem(f"All Topics ({total})")
        all_item.setData(Qt.ItemDataRole.UserRole, "")
        self._category_list.addItem(all_item)

        for cat, label, count in categories:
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
        q_note = f" matching '{query.strip()}'" if query.strip() else ""
        self._result_summary.setText(
            f"Showing {len(self._articles)} of {self._service.total_articles()} article(s) "
            f"in {cat_label}{q_note} - stored locally for offline use"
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
            f"<span style='background-color: {p.primary_subtle.hex()}; color: {p.primary.hex()}; "
            f"padding: 2px 7px; font-size: 11px;'>"
            f"{html.escape(tag)}</span>"
            for tag in article.tags
        )
        body_html = render_markdown_to_html(article.body_markdown, palette=p)
        doc_html = f"""
        <div style="font-family: {TYPOGRAPHY.family}; font-size: {TYPOGRAPHY.size_base}px; line-height: 1.6; color: {p.text_primary.hex()};">
            <p style="font-size: 11px; color: {p.primary.hex()}; font-weight: 600; margin-top: 0; margin-bottom: 4px;">
                {cat_label.upper()} &bull; OFFLINE GUIDE &bull; UPDATED {html.escape(article.updated_on)}
            </p>
            <h1 style="margin-top: 2px; margin-bottom: 6px; font-size: 21px; color: {p.text_primary.hex()};">
                {html.escape(article.title)}
            </h1>
            <p style="color: {p.text_secondary.hex()}; margin-top: 0; margin-bottom: 12px; font-size: 13px;">
                {html.escape(article.summary)}
            </p>
            <hr style="border: none; border-top: 1px solid {p.border_subtle.hex()}; margin-bottom: 12px;" />
            {body_html}
            <hr style="border: none; border-top: 1px solid {p.border_subtle.hex()}; margin-top: 16px;" />
            <p style="font-size: 11px; color: {p.text_secondary.hex()};"><b>Tags:</b>&nbsp;{tags_html}</p>
        </div>
        """
        self._reader.setHtml(doc_html)
        self._populate_related_buttons(article)

    def _clear_related_buttons(self) -> None:
        while self._related_grid.count():
            child = self._related_grid.takeAt(0)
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
        # Full-width stacked buttons avoid horizontal truncation and escape '&' mnemonics.
        for idx, rel in enumerate(related):
            btn_label = f"{rel.title}  ({CATEGORY_LABELS[rel.category]})".replace("&", "&&")
            btn = QPushButton(btn_label)
            btn.setObjectName("ChipButton")
            btn.setToolTip(f"{CATEGORY_LABELS[rel.category]} - {rel.summary}")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet("text-align: left; padding: 5px 12px;")
            btn.clicked.connect(lambda checked=False, rid=rel.id: self.open_article_by_id(rid))
            self._related_grid.addWidget(btn, idx, 0)
        self._related_grid.setColumnStretch(0, 1)
        self._related_container.show()
