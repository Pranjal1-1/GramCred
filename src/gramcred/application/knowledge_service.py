"""Application service for the offline Knowledge Center.

Provides fast, deterministic, 100% offline search, category filtering,
article lookup, and related-article traversal over the local corpus.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from gramcred.domain.entities.knowledge import (
    CATEGORY_LABELS,
    KnowledgeArticle,
    KnowledgeCategory,
)

if TYPE_CHECKING:
    from collections.abc import Sequence


class KnowledgeService:
    """Offline-first documentation catalog and search service."""

    def __init__(self, articles: Sequence[KnowledgeArticle] | None = None) -> None:
        if articles is None:
            from gramcred.infrastructure.knowledge.catalog import KNOWLEDGE_ARTICLES

            self._articles: tuple[KnowledgeArticle, ...] = KNOWLEDGE_ARTICLES
        else:
            self._articles = tuple(articles)
        self._by_id: dict[str, KnowledgeArticle] = {a.id: a for a in self._articles}

    def list_categories(self) -> list[tuple[KnowledgeCategory, str, int]]:
        """Return ``(category, label, article_count)`` in canonical display order."""
        counts: dict[KnowledgeCategory, int] = {}
        for article in self._articles:
            counts[article.category] = counts.get(article.category, 0) + 1
        return [
            (cat, CATEGORY_LABELS[cat], counts.get(cat, 0))
            for cat in KnowledgeCategory
        ]

    def total_articles(self) -> int:
        """Return total number of locally bundled articles."""
        return len(self._articles)

    def get_article(self, article_id: str) -> KnowledgeArticle | None:
        """Look up a single article by stable ID."""
        return self._by_id.get(article_id)

    def get_related_articles(self, article: KnowledgeArticle) -> list[KnowledgeArticle]:
        """Return valid related articles referenced by ``article``."""
        results: list[KnowledgeArticle] = []
        for rel_id in article.related_ids:
            found = self._by_id.get(rel_id)
            if found is not None and found.id != article.id:
                results.append(found)
        return results

    def search_articles(
        self,
        query: str = "",
        *,
        category: KnowledgeCategory | None = None,
    ) -> list[KnowledgeArticle]:
        """Filter and rank articles by category and keyword tokens.

        Matching is case-insensitive and fully offline. Title and tag matches
        receive higher relevance weight than body matches.
        """
        candidates = (
            [a for a in self._articles if a.category == category]
            if category is not None
            else list(self._articles)
        )
        cleaned = query.strip().lower()
        if not cleaned:
            return candidates

        tokens = [tok for tok in cleaned.split() if tok]
        if not tokens:
            return candidates

        scored: list[tuple[int, int, KnowledgeArticle]] = []
        for index, article in enumerate(candidates):
            title_l = article.title.lower()
            summary_l = article.summary.lower()
            tags_l = " ".join(article.tags).lower()
            body_l = article.body_markdown.lower()

            score = 0
            all_tokens_present = True
            for tok in tokens:
                tok_score = 0
                if tok in title_l:
                    tok_score += 10
                if tok in tags_l:
                    tok_score += 6
                if tok in summary_l:
                    tok_score += 4
                if tok in body_l:
                    tok_score += 1
                if tok_score == 0:
                    all_tokens_present = False
                score += tok_score

            # Require all query tokens when multi-word search matches exist;
            # keep partial matches only if score is strong via title/tags.
            if all_tokens_present:
                score += 20
                scored.append((-score, index, article))
            elif len(tokens) > 1 and score >= 6:
                scored.append((-score, index, article))

        scored.sort(key=lambda item: (item[0], item[1]))
        return [item[2] for item in scored]


__all__ = ["KnowledgeService"]
