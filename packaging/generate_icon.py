"""Generate GramCred's multi-resolution Windows .ico and .png app icons via QtSvg."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_BRAND_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
  <rect x="12" y="12" width="232" height="232" rx="52" fill="#0B6E8C"/>
  <rect x="22" y="22" width="212" height="212" rx="44" fill="none" stroke="#38B2D6" stroke-opacity="0.45" stroke-width="6"/>
  <path d="M62 174 L104 126 L136 154 L190 86" fill="none" stroke="#FFFFFF" stroke-width="20" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="190" cy="86" r="16" fill="#7DD3FC"/>
  <path d="M62 198 H194" fill="none" stroke="#FFFFFF" stroke-opacity="0.35" stroke-width="10" stroke-linecap="round"/>
</svg>"""


def generate_icons(out_dir: Path) -> Path:
    """Render PNG-in-ICO frames (16..256 px) plus a 256px PNG preview."""
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    del app
    out_dir.mkdir(parents=True, exist_ok=True)
    renderer = QSvgRenderer(QByteArray(_BRAND_SVG))
    sizes = (16, 24, 32, 48, 64, 128, 256)
    frames: list[tuple[int, bytes]] = []

    for sz in sizes:
        pm = QPixmap(sz, sz)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        renderer.render(painter)
        painter.end()
        if sz == 256:
            pm.save(str(out_dir / "gramcred.png"), "PNG")
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pm.save(buf, "PNG")
        buf.close()
        frames.append((sz, bytes(ba)))

    ico = bytearray(struct.pack("<HHH", 0, 1, len(frames)))
    offset = 6 + 16 * len(frames)
    entries = bytearray()
    blob = bytearray()
    for sz, data in frames:
        dim = 0 if sz >= 256 else sz
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        blob += data
        offset += len(data)

    ico_path = out_dir / "gramcred.ico"
    ico_path.write_bytes(bytes(ico + entries + blob))
    return ico_path


def main() -> int:
    out_dir = Path(__file__).resolve().parent / "assets"
    ico_path = generate_icons(out_dir)
    print(f"Generated {ico_path} ({ico_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
