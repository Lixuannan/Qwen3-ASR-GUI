"""App icon artwork, drawn with the macOS app-icon grid.

Apple's Big Sur icon template puts an 824 pt rounded square on a 1024 pt
canvas (10% breathing room), uses a ~185.4 pt corner radius relative to that
tile and casts a soft shadow into the margin. Rendering from a shared master
keeps the Dock icon and the bundled ``.icns`` identical.
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer

from . import icons, theme

#: Canvas edge in points.
CANVAS = 1024
#: Tile edge as a fraction of the canvas (824 / 1024).
TILE_RATIO = 824 / 1024
#: Corner radius as a fraction of the tile (185.4 / 824).
RADIUS_RATIO = 185.4 / 824
#: Waveform width as a fraction of the tile.
GLYPH_RATIO = 0.50

_MASTER: QImage | None = None


def _draw_tile(
    painter: QPainter, canvas: int, *, shadow_alpha: int, glyph_ratio: float
) -> None:
    tile = QRectF(
        canvas * (1 - TILE_RATIO) / 2,
        canvas * (1 - TILE_RATIO) / 2,
        canvas * TILE_RATIO,
        canvas * TILE_RATIO,
    )
    radius = tile.width() * RADIUS_RATIO

    # Soft shadow: paint a small tile, then let the smooth upscale blur it.
    grid = QImage(160, 160, QImage.Format.Format_ARGB32_Premultiplied)
    grid.fill(Qt.GlobalColor.transparent)
    shadow_painter = QPainter(grid)
    shadow_painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    shadow_painter.setPen(Qt.PenStyle.NoPen)
    shadow_painter.setBrush(QColor(0, 0, 0, shadow_alpha))
    factor = grid.width() / canvas
    shadow_rect = QRectF(
        tile.x() * factor,
        tile.y() * factor + 2.2,
        tile.width() * factor,
        tile.height() * factor,
    )
    shadow_painter.drawRoundedRect(
        shadow_rect, radius * factor, radius * factor
    )
    shadow_painter.end()
    painter.drawImage(
        QRectF(0, 0, canvas, canvas),
        grid.scaled(
            canvas,
            canvas,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ),
    )

    gradient = QLinearGradient(tile.topLeft(), tile.bottomLeft())
    gradient.setColorAt(0.0, QColor("#4B86F8"))
    gradient.setColorAt(0.55, theme.color(theme.ACCENT))
    gradient.setColorAt(1.0, QColor("#2A63D9"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawRoundedRect(tile, radius, radius)

    renderer = QSvgRenderer(QByteArray(icons.svg("waveform", "#FFFFFF").encode()))
    side = tile.width() * glyph_ratio
    renderer.render(
        painter,
        QRectF(
            tile.center().x() - side / 2,
            tile.center().y() - side / 2,
            side,
            side,
        ),
    )


def _build_master() -> QImage:
    canvas = CANVAS * 4
    image = QImage(canvas, canvas, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    _draw_tile(painter, canvas, shadow_alpha=105, glyph_ratio=GLYPH_RATIO)
    painter.end()
    return image


def render_app_icon(size: int) -> QImage:
    """Return the app icon at ``size`` px, honouring the macOS icon grid."""
    global _MASTER
    if _MASTER is None:
        _MASTER = _build_master()

    if size >= 128:
        return _MASTER.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    # Tiny sizes get a simpler, slightly larger glyph and a lighter shadow.
    canvas = 256
    image = QImage(canvas, canvas, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    _draw_tile(painter, canvas, shadow_alpha=70, glyph_ratio=0.56)
    painter.end()
    return image.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def app_pixmap(size: int, dpr: float = 2.0) -> QPixmap:
    """Physical-pixel pixmap for ``QIcon`` (``size`` is in logical points)."""
    pixmap = QPixmap.fromImage(render_app_icon(int(size * dpr)))
    pixmap.setDevicePixelRatio(dpr)
    return pixmap
