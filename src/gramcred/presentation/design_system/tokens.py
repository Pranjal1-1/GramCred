"""GramCred design system — token definitions.

All visual constants are defined here BEFORE any screens are built.
Follows docs/05_UI_UX_SPECIFICATION.md and docs/18_PREMIUM_UI_IMPLEMENTATION.md.

Design tokens cover:
- Color palette (light + dark)
- Typography scale
- Spacing (4px base grid)
- Border radii
- Elevation / shadows
- Control heights
- Animation durations
- Focus states
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import NamedTuple


class Color(NamedTuple):
    """RGBA color value."""

    r: int
    g: int
    b: int
    a: int = 255

    def hex(self) -> str:
        """Return #RRGGBB hex string."""
        return f"#{self.r:02x}{self.g:02x}{self.b:02x}"

    def rgba_str(self) -> str:
        """Return rgba() CSS-style string for QSS."""
        return f"rgba({self.r}, {self.g}, {self.b}, {self.a})"

    def with_alpha(self, alpha: int) -> Color:
        """Return a copy with modified alpha."""
        return Color(self.r, self.g, self.b, alpha)


# ── Color Palette ──────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ColorPalette:
    """Complete color palette for a theme mode."""

    # Brand
    primary: Color
    primary_hover: Color
    primary_pressed: Color
    primary_subtle: Color

    # Semantic
    success: Color
    warning: Color
    danger: Color
    info: Color

    # Surfaces
    background: Color
    surface: Color
    surface_elevated: Color
    surface_sunken: Color

    # Sidebar
    sidebar_bg: Color
    sidebar_text: Color
    sidebar_text_muted: Color
    sidebar_active_bg: Color
    sidebar_hover_bg: Color
    sidebar_icon: Color

    # Text
    text_primary: Color
    text_secondary: Color
    text_tertiary: Color
    text_disabled: Color
    text_on_primary: Color
    text_on_danger: Color

    # Borders
    border: Color
    border_subtle: Color
    border_focus: Color

    # Status
    status_online: Color
    status_offline: Color
    status_syncing: Color
    status_error: Color

    # Risk badges
    risk_high: Color
    risk_medium: Color
    risk_low: Color


LIGHT_PALETTE = ColorPalette(
    # Brand — deep teal-blue
    primary=Color(15, 98, 130),
    primary_hover=Color(12, 82, 110),
    primary_pressed=Color(10, 68, 92),
    primary_subtle=Color(230, 244, 249),

    # Semantic
    success=Color(22, 135, 67),
    warning=Color(196, 142, 22),
    danger=Color(195, 47, 39),
    info=Color(41, 112, 175),

    # Surfaces
    background=Color(248, 249, 251),
    surface=Color(255, 255, 255),
    surface_elevated=Color(255, 255, 255),
    surface_sunken=Color(241, 243, 246),

    # Sidebar
    sidebar_bg=Color(24, 32, 44),
    sidebar_text=Color(220, 225, 232),
    sidebar_text_muted=Color(145, 155, 170),
    sidebar_active_bg=Color(15, 98, 130),
    sidebar_hover_bg=Color(35, 45, 60),
    sidebar_icon=Color(145, 155, 170),

    # Text
    text_primary=Color(23, 27, 33),
    text_secondary=Color(88, 96, 108),
    text_tertiary=Color(135, 143, 155),
    text_disabled=Color(180, 186, 194),
    text_on_primary=Color(255, 255, 255),
    text_on_danger=Color(255, 255, 255),

    # Borders
    border=Color(216, 222, 230),
    border_subtle=Color(234, 237, 242),
    border_focus=Color(15, 98, 130),

    # Status
    status_online=Color(22, 135, 67),
    status_offline=Color(135, 143, 155),
    status_syncing=Color(41, 112, 175),
    status_error=Color(195, 47, 39),

    # Risk
    risk_high=Color(195, 47, 39),
    risk_medium=Color(196, 142, 22),
    risk_low=Color(22, 135, 67),
)

DARK_PALETTE = ColorPalette(
    # Brand
    primary=Color(56, 163, 204),
    primary_hover=Color(72, 178, 216),
    primary_pressed=Color(88, 192, 226),
    primary_subtle=Color(20, 42, 55),

    # Semantic
    success=Color(58, 178, 106),
    warning=Color(228, 176, 52),
    danger=Color(228, 82, 74),
    info=Color(82, 156, 212),

    # Surfaces
    background=Color(18, 20, 24),
    surface=Color(28, 31, 37),
    surface_elevated=Color(38, 42, 50),
    surface_sunken=Color(14, 16, 19),

    # Sidebar
    sidebar_bg=Color(14, 16, 20),
    sidebar_text=Color(200, 208, 218),
    sidebar_text_muted=Color(120, 130, 148),
    sidebar_active_bg=Color(56, 163, 204, 40),
    sidebar_hover_bg=Color(35, 40, 50),
    sidebar_icon=Color(120, 130, 148),

    # Text
    text_primary=Color(230, 234, 240),
    text_secondary=Color(162, 170, 182),
    text_tertiary=Color(112, 120, 134),
    text_disabled=Color(72, 78, 88),
    text_on_primary=Color(255, 255, 255),
    text_on_danger=Color(255, 255, 255),

    # Borders
    border=Color(48, 54, 64),
    border_subtle=Color(38, 42, 50),
    border_focus=Color(56, 163, 204),

    # Status
    status_online=Color(58, 178, 106),
    status_offline=Color(112, 120, 134),
    status_syncing=Color(82, 156, 212),
    status_error=Color(228, 82, 74),

    # Risk
    risk_high=Color(228, 82, 74),
    risk_medium=Color(228, 176, 52),
    risk_low=Color(58, 178, 106),
)


# ── Typography ─────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class TypographyScale:
    """Typography tokens — font family and size scale."""

    family: str = "Segoe UI"
    family_mono: str = "Cascadia Code, Consolas, monospace"

    # Size scale (px)
    size_xs: int = 11
    size_sm: int = 12
    size_base: int = 13
    size_md: int = 14
    size_lg: int = 16
    size_xl: int = 20
    size_2xl: int = 24
    size_3xl: int = 32

    # Weights
    weight_regular: int = 400
    weight_medium: int = 500
    weight_semibold: int = 600
    weight_bold: int = 700

    # Line heights
    line_height_tight: float = 1.2
    line_height_normal: float = 1.45
    line_height_relaxed: float = 1.65


TYPOGRAPHY = TypographyScale()


# ── Spacing ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class SpacingScale:
    """Spacing tokens on a 4px base grid."""

    xxs: int = 2
    xs: int = 4
    sm: int = 8
    md: int = 12
    base: int = 16
    lg: int = 20
    xl: int = 24
    xxl: int = 32
    xxxl: int = 48


SPACING = SpacingScale()


# ── Radii ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class RadiiScale:
    """Border radius tokens."""

    none: int = 0
    sm: int = 4
    md: int = 6
    lg: int = 8
    xl: int = 12
    full: int = 9999


RADII = RadiiScale()


# ── Elevation ──────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ElevationTokens:
    """Shadow / elevation tokens (CSS box-shadow syntax for QSS)."""

    shadow_sm: str = "0 1px 2px rgba(0, 0, 0, 0.06)"
    shadow_md: str = "0 2px 8px rgba(0, 0, 0, 0.10)"
    shadow_lg: str = "0 4px 16px rgba(0, 0, 0, 0.14)"
    shadow_xl: str = "0 8px 32px rgba(0, 0, 0, 0.18)"


ELEVATION = ElevationTokens()


# ── Controls ───────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ControlTokens:
    """Standard control dimensions."""

    height_sm: int = 28
    height_md: int = 32
    height_lg: int = 36
    height_xl: int = 40

    icon_sm: int = 16
    icon_md: int = 20
    icon_lg: int = 24

    sidebar_width: int = 240
    sidebar_collapsed_width: int = 56
    topbar_height: int = 48
    statusbar_height: int = 28


CONTROLS = ControlTokens()


# ── Animation ──────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class AnimationTokens:
    """Animation duration tokens (milliseconds)."""

    instant: int = 50
    fast: int = 120
    normal: int = 200
    slow: int = 300
    enter: int = 250
    exit: int = 200


ANIMATION = AnimationTokens()


# ── Focus ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class FocusTokens:
    """Focus ring styling tokens."""

    width: int = 2
    offset: int = 2
    # Color comes from palette.border_focus


FOCUS = FocusTokens()
