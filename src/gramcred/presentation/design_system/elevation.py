"""Native Qt elevation helper using QGraphicsDropShadowEffect.

Qt QSS ignores CSS ``box-shadow``. Apply restrained native drop shadows ONLY
on elevated surfaces (popovers, toasts, floating menus, dialogs) — never on
large scrolling tables, chart views, or dense card grids where offscreen effect
buffers hurt rendering speed.
"""

from __future__ import annotations

from enum import Enum

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget

from gramcred.presentation.design_system.tokens import DARK_PALETTE, ColorPalette


class ElevationLevel(Enum):
    """Restrained native elevation tiers."""

    NONE = "none"
    POPOVER = "popover"
    MODAL = "modal"


_SPEC: dict[ElevationLevel, tuple[float, float, int, int]] = {
    # (blur_radius, y_offset, light_alpha, dark_alpha)
    ElevationLevel.POPOVER: (16.0, 4.0, 28, 92),
    ElevationLevel.MODAL: (24.0, 8.0, 44, 124),
}


def frameless_shadow_margin(level: ElevationLevel) -> int:
    """Recommended outer layout margin (px) so frameless shadows are not clipped."""
    if level == ElevationLevel.NONE:
        return 0
    blur, y_offset, _, _ = _SPEC[level]
    return int(blur + y_offset)


def clear_elevation(widget: QWidget) -> None:
    """Detach any graphics effect cleanly from ``widget``."""
    if widget.graphicsEffect() is not None:
        widget.setGraphicsEffect(None)  # type: ignore[arg-type]


def apply_elevation(
    widget: QWidget,
    level: ElevationLevel,
    palette: ColorPalette | None = None,
) -> QGraphicsDropShadowEffect | None:
    """Attach a restrained native Qt drop shadow to ``widget``.

    Passing ``ElevationLevel.NONE`` detaches any existing effect. Callers using
    frameless dialogs/popovers should pair this with
    ``Qt.WidgetAttribute.WA_TranslucentBackground`` and outer margins matching
    ``frameless_shadow_margin(level)`` so the shadow is not clipped.
    """
    if level == ElevationLevel.NONE:
        clear_elevation(widget)
        return None

    blur, y_offset, light_alpha, dark_alpha = _SPEC[level]
    is_dark = palette is DARK_PALETTE
    alpha = dark_alpha if is_dark else light_alpha

    existing = widget.graphicsEffect()
    if isinstance(existing, QGraphicsDropShadowEffect):
        effect = existing
    else:
        effect = QGraphicsDropShadowEffect(widget)
        widget.setGraphicsEffect(effect)

    effect.setBlurRadius(blur)
    effect.setOffset(0.0, y_offset)
    effect.setColor(QColor(0, 0, 0, alpha))
    return effect
