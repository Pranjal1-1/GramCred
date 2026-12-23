"""Offline Knowledge Center domain entities.

No framework dependencies. Supports fully offline, local documentation
covering financial management, forecasting, risk, enterprise management,
tutorials, and troubleshooting.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class KnowledgeCategory(StrEnum):
    """Top-level Knowledge Center topic categories."""

    FINANCIAL_MANAGEMENT = "financial_management"
    FORECASTING = "forecasting"
    RISK_MANAGEMENT = "risk_management"
    ENTERPRISE_MANAGEMENT = "enterprise_management"
    TUTORIALS = "tutorials"
    HELP_TROUBLESHOOTING = "help_troubleshooting"


CATEGORY_LABELS: dict[KnowledgeCategory, str] = {
    KnowledgeCategory.FINANCIAL_MANAGEMENT: "Financial Management",
    KnowledgeCategory.FORECASTING: "Forecasting",
    KnowledgeCategory.RISK_MANAGEMENT: "Risk Management",
    KnowledgeCategory.ENTERPRISE_MANAGEMENT: "Enterprise Management",
    KnowledgeCategory.TUTORIALS: "Application Tutorials",
    KnowledgeCategory.HELP_TROUBLESHOOTING: "Help & Troubleshooting",
}


@dataclass(frozen=True)
class KnowledgeArticle:
    """Single offline Knowledge Center article."""

    id: str
    title: str
    category: KnowledgeCategory
    summary: str
    tags: tuple[str, ...]
    body_markdown: str
    related_ids: tuple[str, ...] = ()
    updated_on: str = "2026-01-01"


__all__ = [
    "CATEGORY_LABELS",
    "KnowledgeArticle",
    "KnowledgeCategory",
]
