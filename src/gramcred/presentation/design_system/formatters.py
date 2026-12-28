"""Shared human-friendly formatters for financial, date, size, and enum display.

Prevents raw minor-unit integers (e.g. ``-650000 minor``) and raw ISO UTC
timestamps (e.g. ``2026-12-23T11:55:49.446450Z``) from leaking into the UI.
All monetary formatting uses exact Decimal conversion (never floats).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from gramcred.domain.entities.financial import minor_to_decimal

_MINOR_TOKEN_RE = re.compile(r"(-?\d+)\s+minor\b")
_MINOR_WITH_CCY_RE = re.compile(r"(-?\d+)\s+minor\s+\(([A-Z]{3})\)")
_LOAN_MINOR_RE = re.compile(r"loan=(-?\d+)\s+minor\b", re.IGNORECASE)


def format_currency(amount_minor: int | float, currency: str = "INR", *, signed: bool = False) -> str:
    """Format an exact integer minor-unit amount as ``INR 12,500.50``."""
    dec = minor_to_decimal(round(amount_minor))
    prefix = "+" if signed and dec > 0 else ""
    if dec < 0:
        return f"-{currency} {abs(dec):,.2f}"
    return f"{prefix}{currency} {dec:,.2f}"


def format_compact_currency(amount_minor: int | float, currency: str = "INR") -> str:
    """Format large currency amounts compactly for chart axes.

    Uses Indian numbering suffixes (``k``, ``L``, ``Cr``) for ``INR`` and
    international suffixes (``k``, ``M``, ``B``) for other currencies.
    """
    ccy = currency.strip().upper() or "INR"
    val = float(minor_to_decimal(round(amount_minor)))
    sign = "-" if val < 0 else ""
    mag = abs(val)
    if ccy == "INR":
        if mag >= 10_000_000:
            return f"{sign}{ccy} {mag / 10_000_000:.1f}Cr"
        if mag >= 100_000:
            return f"{sign}{ccy} {mag / 100_000:.1f}L"
        if mag >= 1_000:
            return f"{sign}{ccy} {mag / 1_000:.1f}k"
        return f"{sign}{ccy} {mag:,.0f}"
    if mag >= 1_000_000_000:
        return f"{sign}{ccy} {mag / 1_000_000_000:.1f}B"
    if mag >= 1_000_000:
        return f"{sign}{ccy} {mag / 1_000_000:.1f}M"
    if mag >= 1_000:
        return f"{sign}{ccy} {mag / 1_000:.1f}k"
    return f"{sign}{ccy} {mag:,.0f}"


def format_datetime_human(iso_ts: str, *, include_time: bool = True) -> str:
    """Convert an ISO-8601 UTC timestamp to ``23 Dec 2026, 11:55 UTC``."""
    raw = iso_ts.strip()
    if not raw:
        return "-"
    try:
        normalized = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is not None:
            dt = dt.astimezone(UTC)
        if include_time:
            return dt.strftime("%d %b %Y, %H:%M UTC")
        return dt.strftime("%d %b %Y")
    except ValueError:
        return raw


def format_date_human(iso_date: str) -> str:
    """Convert ``YYYY-MM-DD`` to ``23 Dec 2026``."""
    raw = iso_date.strip()
    if not raw:
        return "-"
    try:
        dt = datetime.fromisoformat(raw[:10])
        return dt.strftime("%d %b %Y")
    except ValueError:
        return raw


def format_bytes(size_bytes: int) -> str:
    """Format byte counts cleanly (e.g., ``14.2 KB``)."""
    size = max(0, int(size_bytes))
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    if size < 1024 * 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    return f"{size / (1024 * 1024 * 1024):.2f} GB"


def humanize_label(raw: str) -> str:
    """Convert snake_case identifiers (e.g. ``portfolio_summary``) to Title Case."""
    cleaned = raw.strip().replace("_", " ").replace("-", " ")
    if not cleaned:
        return "-"
    return " ".join(
        word.upper() if word.lower() in {"ai", "csv", "json", "pdf", "kyc", "sha", "id"} else word.title()
        for word in cleaned.split()
    )


def format_evidence_text(evidence: str, currency: str = "INR") -> str:
    """Rewrite backend ``<n> minor`` substrings into human-readable currency values."""
    text = _LOAN_MINOR_RE.sub(
        lambda m: f"loan {format_currency(int(m.group(1)), currency)}",
        evidence,
    )
    text = _MINOR_WITH_CCY_RE.sub(
        lambda m: format_currency(int(m.group(1)), m.group(2)),
        text,
    )
    return _MINOR_TOKEN_RE.sub(
        lambda m: format_currency(int(m.group(1)), currency),
        text,
    )


def user_initials(display_name: str) -> str:
    """Extract up to 2 uppercase initials from a user display name."""
    parts = [p for p in display_name.strip().split() if p]
    if not parts:
        return "GC"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


__all__ = [
    "format_bytes",
    "format_compact_currency",
    "format_currency",
    "format_date_human",
    "format_datetime_human",
    "format_evidence_text",
    "humanize_label",
    "user_initials",
]
