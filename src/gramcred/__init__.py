"""GramCred — Offline-first financial intelligence platform."""

from __future__ import annotations

import importlib.metadata
import tomllib
from pathlib import Path


def _resolve_version() -> str:
    """Resolve package version from authoritative ``pyproject.toml`` metadata.

    Order: installed distribution metadata -> source-tree ``pyproject.toml`` ->
    frozen-binary fallback matching the current ``pyproject.toml`` release.
    """
    try:
        return importlib.metadata.version("gramcred")
    except importlib.metadata.PackageNotFoundError:
        pass
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    if pyproject.is_file():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            version = data.get("project", {}).get("version")
            if isinstance(version, str) and version.strip():
                return version.strip()
        except Exception:
            pass
    return "0.1.0"


__version__ = _resolve_version()
__app_name__ = "GramCred"
