"""GramCred design system — Calm Precision Fintech tokens.

All visual constants live here so Light and Dark themes share a single,
consistent geometric, typographic, and semantic vocabulary.
"""

from __future__ import annotations

from dataclasses import dataclass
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
        """Return CSS rgba() string suitable for Qt stylesheets."""
        alpha = round(self.a / 255, 3) if self.a < 255 else 1
        if alpha == 1:
            return f"rgba({self.r}, {self.g}, {self.b}, 255)"
        return f"rgba({self.r}, {self.g}, {self.b}, {self.a})"

    def css_rgba(self) -> str:
        """Return Qt-safe rgba(r, g, b, a_0_255) string."""
        return f"rgba({self.r}, {self.g}, {self.b}, {self.a})"

    def with_alpha(self, alpha: int) -> Color:
        """Return a copy with modified alpha channel (0..255)."""
        return Color(self.r, self.g, self.b, max(0, min(255, alpha)))


@dataclass(frozen=True)
class ColorPalette:
    """Complete color palette for a theme mode."""

    # Brand — Deep Slate-Teal
    primary: Color
    primary_hover: Color
    primary_pressed: Color
    primary_subtle: Color
    primary_border: Color

    # Semantic
    success: Color
    success_subtle: Color
    warning: Color
    warning_subtle: Color
    danger: Color
    danger_subtle: Color
    info: Color
    info_subtle: Color

    # Surfaces
    background: Color
    surface: Color
    surface_elevated: Color
    surface_sunken: Color
    surface_hover: Color

    # Sidebar (anchored dark slate in both modes for clear structural hierarchy)
    sidebar_bg: Color
    sidebar_border: Color
    sidebar_text: Color
    sidebar_text_muted: Color
    sidebar_active_bg: Color
    sidebar_active_text: Color
    sidebar_accent: Color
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
    border_control: Color
    border_focus: Color

    # Status indicators
    status_online: Color
    status_offline: Color
    status_syncing: Color
    status_error: Color

    # Risk bands
    risk_high: Color
    risk_medium: Color
    risk_low: Color

    # Chart series (colorblind-considerate slate-teal fintech harmony)
    chart_income: Color
    chart_expense: Color
    chart_net: Color
    chart_forecast: Color
    chart_band: Color
    chart_grid: Color
    chart_axis: Color


LIGHT_PALETTE = ColorPalette(
    # Brand — Deep Slate-Teal
    primary=Color(11, 110, 140),          # #0B6E8C
    primary_hover=Color(9, 92, 117),      # #095C75
    primary_pressed=Color(7, 76, 97),     # #074C61
    primary_subtle=Color(227, 242, 247),  # #E3F2F7
    primary_border=Color(173, 214, 227),  # #ADD6E3

    # Semantic (WCAG 2.2 AA normal text >= 4.5:1 on white & subtle tints)
    success=Color(17, 107, 52),           # #116B34 (5.82:1 on #E2F5E9)
    success_subtle=Color(226, 245, 233),  # #E2F5E9
    warning=Color(180, 83, 9),            # #B45309
    warning_subtle=Color(254, 243, 220),  # #FEF3DC
    danger=Color(185, 28, 28),            # #B91C1C
    danger_subtle=Color(254, 230, 230),   # #FEE6E6
    info=Color(29, 111, 165),             # #1D6FA5
    info_subtle=Color(227, 241, 251),     # #E3F1FB

    # Neutral slate surfaces
    background=Color(244, 246, 249),      # #F4F6F9
    surface=Color(255, 255, 255),         # #FFFFFF
    surface_elevated=Color(255, 255, 255),
    surface_sunken=Color(236, 239, 244),  # #ECEFF4
    surface_hover=Color(240, 243, 248),   # #F0F3F8

    # Anchored slate-navy sidebar
    sidebar_bg=Color(17, 24, 39),         # #111827
    sidebar_border=Color(31, 41, 55),     # #1F2937
    sidebar_text=Color(209, 213, 219),    # #D1D5DB
    sidebar_text_muted=Color(129, 140, 158),  # #818C9E
    sidebar_active_bg=Color(11, 110, 140, 56),
    sidebar_active_text=Color(255, 255, 255),
    sidebar_accent=Color(56, 178, 214),   # #38B2D6
    sidebar_hover_bg=Color(30, 41, 59),   # #1E293B
    sidebar_icon=Color(156, 163, 175),    # #9CA3AF

    # Ink text hierarchy (text_tertiary >= 4.5:1 on surface, bg & sunken)
    text_primary=Color(20, 27, 36),       # #141B24
    text_secondary=Color(82, 96, 113),    # #526071
    text_tertiary=Color(89, 104, 122),    # #59687A (5.70:1 on #FFFFFF)
    text_disabled=Color(168, 178, 191),   # #A8B2BF
    text_on_primary=Color(255, 255, 255),
    text_on_danger=Color(255, 255, 255),

    # Hairline & interactive control borders (border_control >= 3.0:1 WCAG 1.4.11)
    border=Color(209, 217, 227),          # #D1D9E3
    border_subtle=Color(224, 230, 238),   # #E0E6EE
    border_control=Color(118, 133, 153),  # #768599 (3.76:1 surface, 3.47:1 bg)
    border_focus=Color(11, 110, 140),     # #0B6E8C

    # Status
    status_online=Color(17, 107, 52),
    status_offline=Color(89, 104, 122),
    status_syncing=Color(29, 111, 165),
    status_error=Color(185, 28, 28),

    # Risk
    risk_high=Color(185, 28, 28),
    risk_medium=Color(180, 83, 9),
    risk_low=Color(17, 107, 52),

    # Chart series
    chart_income=Color(17, 107, 52),
    chart_expense=Color(185, 28, 28),
    chart_net=Color(11, 110, 140),
    chart_forecast=Color(29, 111, 165),
    chart_band=Color(29, 111, 165, 42),
    chart_grid=Color(224, 230, 238),
    chart_axis=Color(82, 96, 113),
)

DARK_PALETTE = ColorPalette(
    # Brand — Luminous Slate-Teal tuned for dark obsidian surfaces
    primary=Color(56, 178, 214),          # #38B2D6
    primary_hover=Color(82, 195, 227),    # #52C3E3
    primary_pressed=Color(40, 152, 186),  # #2898BA
    primary_subtle=Color(20, 48, 62),     # #14303E
    primary_border=Color(42, 98, 122),    # #2A627A

    # Semantic
    success=Color(52, 211, 153),          # #34D399
    success_subtle=Color(16, 51, 41),     # #103329
    warning=Color(251, 191, 36),          # #FBBF24
    warning_subtle=Color(59, 44, 16),     # #3B2C10
    danger=Color(248, 113, 113),          # #F87171
    danger_subtle=Color(61, 24, 28),      # #3D181C
    info=Color(96, 165, 250),             # #60A5FA
    info_subtle=Color(22, 42, 68),        # #162A44

    # Obsidian neutral slate surfaces
    background=Color(15, 19, 26),         # #0F131A
    surface=Color(23, 28, 38),            # #171C26
    surface_elevated=Color(32, 38, 52),   # #202634
    surface_sunken=Color(12, 15, 21),     # #0C0F15
    surface_hover=Color(30, 36, 49),      # #1E2431

    # Deepened anchored sidebar
    sidebar_bg=Color(11, 15, 23),         # #0B0F17
    sidebar_border=Color(30, 38, 52),     # #1E2634
    sidebar_text=Color(196, 206, 222),    # #C4CEDE
    sidebar_text_muted=Color(112, 126, 148),  # #707E94
    sidebar_active_bg=Color(56, 163, 204, 40),
    sidebar_active_text=Color(241, 245, 249),
    sidebar_accent=Color(56, 178, 214),
    sidebar_hover_bg=Color(24, 31, 44),   # #181F2C
    sidebar_icon=Color(138, 152, 174),    # #8A98AE

    # High-contrast text (text_tertiary >= 4.5:1 on surface, bg & elevated)
    text_primary=Color(230, 236, 245),    # #E6ECF5
    text_secondary=Color(155, 168, 188),  # #9BA8BC
    text_tertiary=Color(132, 147, 169),   # #8493A9 (5.47:1 on #171C26)
    text_disabled=Color(72, 82, 98),      # #485262
    text_on_primary=Color(11, 15, 23),    # Crisp dark ink on luminous teal
    text_on_danger=Color(15, 19, 26),

    # Borders (border_control >= 3.0:1 WCAG 1.4.11 on surface & elevated)
    border=Color(48, 58, 76),             # #303A4C
    border_subtle=Color(36, 44, 58),      # #242C3A
    border_control=Color(102, 117, 142),  # #66758E (3.66:1 surface, 3.24:1 elevated)
    border_focus=Color(56, 178, 214),     # #38B2D6

    # Status
    status_online=Color(52, 211, 153),
    status_offline=Color(132, 147, 169),
    status_syncing=Color(96, 165, 250),
    status_error=Color(248, 113, 113),

    # Risk
    risk_high=Color(248, 113, 113),
    risk_medium=Color(251, 191, 36),
    risk_low=Color(52, 211, 153),

    # Chart series
    chart_income=Color(52, 211, 153),
    chart_expense=Color(248, 113, 113),
    chart_net=Color(56, 178, 214),
    chart_forecast=Color(96, 165, 250),
    chart_band=Color(96, 165, 250, 52),
    chart_grid=Color(36, 44, 58),
    chart_axis=Color(155, 168, 188),
)


@dataclass(frozen=True)
class TypographyScale:
    """Typography tokens — font family and size hierarchy."""

    family: str = "Segoe UI"
    family_mono: str = "Cascadia Code, Consolas, monospace"

    size_xs: int = 11
    size_sm: int = 12
    size_base: int = 13
    size_md: int = 14
    size_lg: int = 16
    size_xl: int = 20
    size_2xl: int = 24
    size_3xl: int = 32

    weight_regular: int = 400
    weight_medium: int = 500
    weight_semibold: int = 600
    weight_bold: int = 700

    line_height_tight: float = 1.2
    line_height_normal: float = 1.45
    line_height_relaxed: float = 1.65


TYPOGRAPHY = TypographyScale()


@dataclass(frozen=True)
class SpacingScale:
    """Spacing tokens on a strict 4px base grid."""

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


@dataclass(frozen=True)
class RadiiScale:
    """Border radius tokens."""

    none: int = 0
    sm: int = 4
    md: int = 6
    lg: int = 8
    xl: int = 10
    pill: int = 9999


RADII = RadiiScale()


@dataclass(frozen=True)
class ElevationTokens:
    """Legacy elevation descriptors kept for backward compatibility.

    NOTE: Qt QSS ignores CSS ``box-shadow`` strings. For real native drop shadows
    on popovers, menus, and modal surfaces, use ``design_system.elevation``.
    """

    shadow_sm: str = "0 1px 2px rgba(0, 0, 0, 0.06)"
    shadow_md: str = "0 2px 8px rgba(0, 0, 0, 0.10)"
    shadow_lg: str = "0 4px 16px rgba(0, 0, 0, 0.14)"
    shadow_xl: str = "0 8px 32px rgba(0, 0, 0, 0.18)"


ELEVATION = ElevationTokens()


@dataclass(frozen=True)
class ControlTokens:
    """Standard component dimensions for consistent Windows desktop density."""

    height_sm: int = 28
    height_md: int = 34
    height_lg: int = 38
    height_xl: int = 42

    icon_sm: int = 16
    icon_md: int = 18
    icon_lg: int = 22

    sidebar_width: int = 236
    sidebar_collapsed_width: int = 64
    topbar_height: int = 56
    statusbar_height: int = 28


CONTROLS = ControlTokens()


@dataclass(frozen=True)
class AnimationTokens:
    """Restrained animation duration tokens (milliseconds)."""

    instant: int = 50
    fast: int = 120
    normal: int = 180
    slow: int = 260
    enter: int = 200
    exit: int = 160


ANIMATION = AnimationTokens()


@dataclass(frozen=True)
class FocusTokens:
    """Accessible focus ring tokens."""

    width: int = 2
    offset: int = 1


FOCUS = FocusTokens()
