"""Crisp monochrome SVG vector icon system rendered via PySide6.QtSvg.

Eliminates inconsistent Windows emoji glyphs across Sidebar, TopBar,
KPI cards, empty states, and dialogs. Icons dynamically adopt any theme
color and render sharply at 100%, 125%, 150%, and 200% DPI scaling.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Clean 24x24 stroke-based geometric vector paths (Lucide-inspired proportions,
# authored specifically for GramCred).
_ICON_PATHS: dict[str, str] = {
    "brand": (
        '<rect x="3" y="3" width="18" height="18" rx="4" fill="{color}" fill-opacity="0.16" '
        'stroke="{color}" stroke-width="1.8"/>'
        '<path d="M7.5 15.5l3-3.5 2.5 2 3.5-5" stroke="{color}" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="16.5" cy="9" r="1.4" fill="{color}"/>'
    ),
    "dashboard": (
        '<rect x="3" y="3" width="7.5" height="7.5" rx="1.8"/>'
        '<rect x="13.5" y="3" width="7.5" height="5" rx="1.8"/>'
        '<rect x="13.5" y="10.5" width="7.5" height="10.5" rx="1.8"/>'
        '<rect x="3" y="13" width="7.5" height="8" rx="1.8"/>'
    ),
    "enterprises": (
        '<path d="M4 21V7a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v14"/>'
        '<path d="M14 11h4a2 2 0 0 1 2 2v8"/>'
        '<path d="M2 21h20"/>'
        '<path d="M8 9h2M8 13h2M8 17h2M17 15h1M17 18h1"/>'
    ),
    "financials": (
        '<rect x="2.5" y="5.5" width="19" height="13" rx="2"/>'
        '<path d="M2.5 10h19"/>'
        '<path d="M6.5 14.5h4"/>'
        '<circle cx="17.5" cy="14.5" r="1.2"/>'
    ),
    "forecasting": (
        '<path d="M3 17l5.5-5.5 4 3.5L20.5 7"/>'
        '<path d="M16 7h4.5v4.5"/>'
        '<path d="M3 20.5h18"/>'
    ),
    "risk": (
        '<path d="M12 3l8 3.5v5.5c0 4.8-3.4 8.2-8 9.5-4.6-1.3-8-4.7-8-9.5V6.5L12 3z"/>'
        '<path d="M12 8.5v4.2"/>'
        '<path d="M12 16h.01"/>'
    ),
    "analytics": (
        '<path d="M4 20h16"/>'
        '<rect x="6" y="11" width="3" height="6" rx="0.8"/>'
        '<rect x="10.5" y="6.5" width="3" height="10.5" rx="0.8"/>'
        '<rect x="15" y="9" width="3" height="8" rx="0.8"/>'
    ),
    "reports": (
        '<path d="M6 3h9l4 4v14a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/>'
        '<path d="M14 3v5h5"/>'
        '<path d="M8.5 13h7M8.5 17h5"/>'
    ),
    "documents": (
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>'
        '<path d="M12 11v5M9.5 13.5h5"/>'
    ),
    "knowledge": (
        '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H12v17H6.5A2.5 2.5 0 0 0 4 22V5.5z"/>'
        '<path d="M20 5.5A2.5 2.5 0 0 0 17.5 3H12v17h5.5A2.5 2.5 0 0 1 20 22V5.5z"/>'
    ),
    "ai": (
        '<path d="M12 3l1.9 4.9L19 9.8l-5.1 1.9L12 16.6l-1.9-4.9L5 9.8l5.1-1.9L12 3z"/>'
        '<path d="M18.5 16.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8.8-2.2z"/>'
    ),
    "admin": (
        '<circle cx="12" cy="12" r="3.2"/>'
        '<path d="M12 2.5v2.4M12 19.1v2.4M4.9 4.9l1.7 1.7M17.4 17.4l1.7 1.7'
        'M2.5 12h2.4M19.1 12h2.4M4.9 19.1l1.7-1.7M17.4 6.6l1.7-1.7"/>'
    ),
    "settings": (
        '<path d="M4 7h10M18 7h2M4 12h4M12 12h8M4 17h12M20 17h0"/>'
        '<circle cx="16" cy="7" r="2"/>'
        '<circle cx="10" cy="12" r="2"/>'
        '<circle cx="18" cy="17" r="2"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="6.5"/>'
        '<path d="M20 20l-4.2-4.2"/>'
    ),
    "sun": (
        '<circle cx="12" cy="12" r="4"/>'
        '<path d="M12 2.5v2M12 19.5v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4'
        'M2.5 12h2M19.5 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'
    ),
    "moon": (
        '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.2 6.2 0 0 0 10.5 10.5z"/>'
    ),
    "lock": (
        '<rect x="5" y="10.5" width="14" height="10" rx="2"/>'
        '<path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>'
    ),
    "shield_check": (
        '<path d="M12 3l8 3.5v5.5c0 4.8-3.4 8.2-8 9.5-4.6-1.3-8-4.7-8-9.5V6.5L12 3z"/>'
        '<path d="M8.8 12.2l2.1 2.2 4.3-4.6"/>'
    ),
    "panel_left": (
        '<rect x="3" y="4" width="18" height="16" rx="2"/>'
        '<path d="M9 4v16"/>'
    ),
    "chevron_right": (
        '<path d="M9 6l6 6-6 6"/>'
    ),
    "chevron_left": (
        '<path d="M15 6l-6 6 6 6"/>'
    ),
    "chevron_down": (
        '<path d="M6 9l6 6 6-6"/>'
    ),
    "log_out": (
        '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/>'
        '<path d="M16 17l5-5-5-5"/>'
        '<path d="M21 12H9"/>'
    ),
    "bell": (
        '<path d="M18 9a6 6 0 1 0-12 0c0 5.5-2.5 7-2.5 7h17S18 14.5 18 9z"/>'
        '<path d="M10.2 19a2 2 0 0 0 3.6 0"/>'
    ),
    "check": (
        '<path d="M5 12.5l4.2 4.2L19 7"/>'
    ),
    "alert": (
        '<path d="M12 4l9 16H3L12 4z"/>'
        '<path d="M12 10v4.2"/>'
        '<path d="M12 17.2h.01"/>'
    ),
    "info": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M12 11v5"/>'
        '<path d="M12 8h.01"/>'
    ),
    "copy": (
        '<rect x="9" y="9" width="11" height="11" rx="2"/>'
        '<path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>'
    ),
    "eye": (
        '<path d="M2.5 12S6 6 12 6s9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6z"/>'
        '<circle cx="12" cy="12" r="2.6"/>'
    ),
    "eye_off": (
        '<path d="M3 3l18 18"/>'
        '<path d="M10.6 6.2A9.8 9.8 0 0 1 12 6c6 0 9.5 6 9.5 6a16.4 16.4 0 0 1-3.1 3.7"/>'
        '<path d="M6.4 6.7C4 8.4 2.5 12 2.5 12S6 18 12 18c1.5 0 2.9-.3 4.1-.9"/>'
    ),
    "upload": (
        '<path d="M12 16V4"/>'
        '<path d="M7.5 8.5L12 4l4.5 4.5"/>'
        '<path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>'
    ),
    "download": (
        '<path d="M12 4v12"/>'
        '<path d="M7.5 11.5L12 16l4.5-4.5"/>'
        '<path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>'
    ),
    "trending_up": (
        '<path d="M3 17l6-6 4 4 8-8"/>'
        '<path d="M16 7h5v5"/>'
    ),
    "trending_down": (
        '<path d="M3 7l6 6 4-4 8 8"/>'
        '<path d="M16 17h5v-5"/>'
    ),
    "wallet": (
        '<path d="M3 7a2 2 0 0 1 2-2h13a1 1 0 0 1 1 1v2"/>'
        '<rect x="3" y="8" width="18" height="11" rx="2"/>'
        '<circle cx="16.5" cy="13.5" r="1.2"/>'
    ),
    "key": (
        '<circle cx="8" cy="14" r="4"/>'
        '<path d="M11 11l9-7M17 6.5l2.5 2.5M14.5 8.5L17 11"/>'
    ),
    "x": (
        '<path d="M6 6l12 12M18 6L6 18"/>'
    ),
    "refresh": (
        '<path d="M20 12a8 8 0 1 1-2.3-5.6L20 8.5"/>'
        '<path d="M20 3.5v5h-5"/>'
    ),
    "user": (
        '<circle cx="12" cy="8.5" r="3.8"/>'
        '<path d="M4.5 20a7.5 7.5 0 0 1 15 0"/>'
    ),
}


def build_svg_bytes(name: str, color: str, *, size: int = 24, stroke_width: float = 1.8) -> bytes:
    """Return raw SVG bytes for a named icon."""
    body = _ICON_PATHS.get(name, _ICON_PATHS["info"])
    if "{color}" in body:
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
            f'viewBox="0 0 24 24" fill="none">{body.format(color=color)}</svg>'
        )
    else:
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
            f'viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="{stroke_width}" stroke-linecap="round" stroke-linejoin="round">'
            f"{body}</svg>"
        )
    return svg.encode("utf-8")


@lru_cache(maxsize=256)
def render_icon_pixmap(
    name: str,
    color: str,
    size: int = 18,
    device_pixel_ratio: float = 2.0,
) -> QPixmap:
    """Render a crisp HiDPI SVG icon into a QPixmap."""
    px_size = max(1, round(size * device_pixel_ratio))
    pixmap = QPixmap(px_size, px_size)
    pixmap.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(build_svg_bytes(name, color, size=24)))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    return pixmap


def svg_icon(name: str, color: str, size: int = 18) -> QIcon:
    """Build a QIcon containing crisp 1x/2x pixmaps for sharp high-DPI rendering."""
    icon = QIcon()
    for dpr in (1.0, 2.0):
        icon.addPixmap(render_icon_pixmap(name, color, size=size, device_pixel_ratio=dpr))
    icon.actualSize(QSize(size, size))
    return icon


__all__ = ["build_svg_bytes", "render_icon_pixmap", "svg_icon"]
