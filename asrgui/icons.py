"""Vector icons rendered from inline SVG, plus the generated QSS assets.

Keeping the SVG source in one place means a single colour is threaded through
every glyph and there is no binary asset to maintain.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from . import theme

_SVG = {
    "waveform": (
        '<path d="M3 10v4M7.5 6.5v11M12 4v16M16.5 8v8M21 10.5v3" '
        'stroke="{color}" stroke-width="1.9" stroke-linecap="round"/>'
    ),
    "plus": '<path d="M12 5v14M5 12h14" stroke="{color}" stroke-width="1.9" stroke-linecap="round"/>',
    "close": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>',
    "copy": (
        '<rect x="9" y="9" width="11" height="11" rx="2.5" stroke="{color}" stroke-width="1.7"/>'
        '<path d="M15.5 6.5A2.5 2.5 0 0 0 13 4H6.5A2.5 2.5 0 0 0 4 6.5V13a2.5 2.5 0 0 0 2.5 2.5" '
        'stroke="{color}" stroke-width="1.7" stroke-linecap="round"/>'
    ),
    "download": (
        '<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5" stroke="{color}" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M5 17.5v1A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-1" stroke="{color}" '
        'stroke-width="1.8" stroke-linecap="round"/>'
    ),
    "play": '<path d="M8 5.5v13l10-6.5z" fill="{color}"/>',
    "stop": '<rect x="7" y="7" width="10" height="10" rx="2" fill="{color}"/>',
    "chevron_down": '<path d="M6 9.5l6 6 6-6" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5" stroke="{color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
    "alert": (
        '<path d="M12 4.5 21 19.5H3z" stroke="{color}" stroke-width="1.7" stroke-linejoin="round"/>'
        '<path d="M12 9.5v4.5" stroke="{color}" stroke-width="1.9" stroke-linecap="round"/>'
        '<circle cx="12" cy="17" r="1.1" fill="{color}"/>'
    ),
    "music": (
        '<path d="M9 18V6.5l10-2V16" stroke="{color}" stroke-width="1.8" stroke-linecap="round" '
        'stroke-linejoin="round"/><circle cx="6.5" cy="18" r="2.6" stroke="{color}" stroke-width="1.8"/>'
        '<circle cx="16.5" cy="16" r="2.6" stroke="{color}" stroke-width="1.8"/>'
    ),
    "sparkle": (
        '<path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1L5 10.5l5.1-1.9z" '
        'stroke="{color}" stroke-width="1.6" stroke-linejoin="round"/>'
    ),
}


def svg(name: str, color: str) -> str:
    body = _SVG[name].replace("{color}", color)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        f'viewBox="0 0 24 24" fill="none">{body}</svg>'
    )


def pixmap(name: str, color: str = theme.TEXT, size: int = 18) -> QPixmap:
    """Render an icon at ``size`` logical px, respecting the screen DPR."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    dpr = app.devicePixelRatio() if app is not None else 1.0
    target = QPixmap(int(size * dpr), int(size * dpr))
    target.setDevicePixelRatio(dpr)
    target.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(svg(name, color).encode("utf-8")))
    painter = QPainter(target)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return target


def icon(name: str, color: str = theme.TEXT, size: int = 18) -> QIcon:
    return QIcon(pixmap(name, color, size))


def app_icon() -> QIcon:
    """macOS-style rounded blue tile with a white waveform."""
    from .iconart import app_pixmap

    result = QIcon()
    for size in (32, 64, 128, 256, 512):
        result.addPixmap(app_pixmap(size))
    return result


def ensure_assets(asset_dir: Path) -> Path:
    """Materialise the SVGs that QSS must reference by path (combo arrow)."""
    asset_dir.mkdir(parents=True, exist_ok=True)
    arrow = asset_dir / "chevron_down.svg"
    content = svg("chevron_down", theme.TEXT_MUTED)
    if not arrow.exists() or arrow.read_text(encoding="utf-8") != content:
        arrow.write_text(content, encoding="utf-8")
    return asset_dir
