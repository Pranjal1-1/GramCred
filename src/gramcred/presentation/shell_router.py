"""Shell page registry and lazy lifecycle controller for GramCred's main window.

Owns:
- Unique key -> QWidget registration inside a single ``QStackedWidget`` (no duplicates).
- Lazy first-visit service binding (only ``eager_bind=True`` pages bind at login).
- Lazy invalidation refreshes driven by ``AppEventBus`` dirty flags.
- Lazy theme propagation (visible page repaints immediately; hidden pages defer).
- Safe error isolation around ``bind()`` and ``refresh()`` so navigation never crashes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog

from gramcred.presentation.design_system.tokens import LIGHT_PALETTE, ColorPalette

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from PySide6.QtWidgets import QStackedWidget, QWidget

logger = structlog.get_logger("gramcred.ui.shell_router")


@dataclass(frozen=True)
class PageSpec:
    """Registration descriptor for one primary application page."""

    key: str
    widget: QWidget
    bind_fn: Callable[[], None] | None = None
    refresh_fn: Callable[[], None] | None = None
    theme_fn: Callable[[ColorPalette], None] | None = None
    eager_bind: bool = False


class PageRegistry:
    """Manages page instances, lazy first-visit binding, dirty refreshes, and lazy theming."""

    def __init__(
        self,
        stack: QStackedWidget,
        *,
        initial_palette: ColorPalette = LIGHT_PALETTE,
    ) -> None:
        self._stack = stack
        self._specs: dict[str, PageSpec] = {}
        self._indices: dict[str, int] = {}
        self._bound_pages: set[str] = set()
        self._dirty_pages: set[str] = set()
        self._dirty_themes: set[str] = set()
        self._active_palette: ColorPalette = initial_palette
        self._active_key: str = ""
        self._context_attached = False

    @property
    def page_indices(self) -> dict[str, int]:
        return dict(self._indices)

    @property
    def active_key(self) -> str:
        return self._active_key

    @property
    def bound_pages(self) -> frozenset[str]:
        return frozenset(self._bound_pages)

    @property
    def dirty_pages(self) -> frozenset[str]:
        return frozenset(self._dirty_pages)

    @property
    def dirty_themes(self) -> frozenset[str]:
        return frozenset(self._dirty_themes)

    def register(self, spec: PageSpec) -> int:
        """Register a unique page inside the backing stack and apply the active theme."""
        if spec.key in self._specs:
            raise ValueError(f"Duplicate page registration key: {spec.key!r}")
        idx = self._stack.addWidget(spec.widget)
        self._specs[spec.key] = spec
        self._indices[spec.key] = idx
        if spec.theme_fn is not None:
            spec.theme_fn(self._active_palette)
        return idx

    def contains(self, key: str) -> bool:
        return key in self._specs

    def attach_context(self, *, eager_bind: bool = False) -> list[tuple[str, Exception]]:
        """Mark authenticated services available and bind eager pages immediately."""
        self._context_attached = True
        self._bound_pages.clear()
        self._dirty_pages.clear()
        errors: list[tuple[str, Exception]] = []

        for key, spec in self._specs.items():
            if eager_bind or spec.eager_bind or key == self._active_key:
                err = self._ensure_bound(key)
                if err is not None:
                    errors.append((key, err))
        return errors

    def mark_dirty(self, keys: Iterable[str]) -> None:
        """Mark non-active registered pages stale for lazy refresh on next visit."""
        for key in keys:
            if key in self._specs and key != self._active_key and key in self._bound_pages:
                self._dirty_pages.add(key)

    def apply_theme(self, palette: ColorPalette) -> None:
        """Apply ``palette`` to the active page immediately; defer hidden pages."""
        self._active_palette = palette
        for key, spec in self._specs.items():
            if spec.theme_fn is None:
                continue
            if key == self._active_key or not self._active_key:
                spec.theme_fn(palette)
                self._dirty_themes.discard(key)
            else:
                self._dirty_themes.add(key)

    def activate(self, key: str) -> tuple[bool, Exception | None]:
        """Switch to ``key`` preserving its widget instance and executing lazy hooks.

        Returns ``(navigated, error)``. ``navigated`` is ``False`` only if ``key``
        is not registered. Bind/refresh errors are caught and returned so the shell
        remains responsive.
        """
        spec = self._specs.get(key)
        if spec is None:
            return False, None

        self._active_key = key
        error: Exception | None = None

        if key in self._dirty_themes:
            self._dirty_themes.discard(key)
            if spec.theme_fn is not None:
                try:
                    spec.theme_fn(self._active_palette)
                except Exception as exc:
                    logger.warning(
                        "shell_router.theme_failed",
                        page=key,
                        error_type=type(exc).__name__,
                    )
                    error = exc

        if self._context_attached and key not in self._bound_pages:
            bind_err = self._ensure_bound(key)
            if bind_err is not None and error is None:
                error = bind_err
        elif key in self._dirty_pages:
            self._dirty_pages.discard(key)
            if spec.refresh_fn is not None:
                try:
                    spec.refresh_fn()
                except Exception as exc:
                    logger.warning(
                        "shell_router.refresh_failed",
                        page=key,
                        error_type=type(exc).__name__,
                    )
                    if error is None:
                        error = exc

        self._stack.setCurrentIndex(self._indices[key])
        return True, error

    def _ensure_bound(self, key: str) -> Exception | None:
        spec = self._specs[key]
        if key in self._bound_pages:
            return None
        if key in self._dirty_themes and spec.theme_fn is not None:
            self._dirty_themes.discard(key)
            try:
                spec.theme_fn(self._active_palette)
            except Exception as exc:
                logger.warning(
                    "shell_router.theme_failed",
                    page=key,
                    error_type=type(exc).__name__,
                )
        if spec.bind_fn is None:
            self._bound_pages.add(key)
            return None
        try:
            spec.bind_fn()
        except Exception as exc:
            logger.warning(
                "shell_router.bind_failed",
                page=key,
                error_type=type(exc).__name__,
            )
            return exc
        self._bound_pages.add(key)
        self._dirty_pages.discard(key)
        return None
