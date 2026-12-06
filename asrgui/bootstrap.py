"""QApplication setup shared by the packaged entry point and self-checks."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication


def resource_root() -> Path:
    """Directory holding bundled resources (``_MEIPASS`` inside a frozen app)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def asset_dir() -> Path:
    """Writable directory for runtime-generated assets (combo chevron)."""
    if getattr(sys, "frozen", False):
        return Path(tempfile.gettempdir()) / "Qwen3-ASR" / "assets"
    return resource_root() / "assets"


def create_app(argv: list[str]) -> QApplication:
    from . import icons, theme

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(argv)
    app.setApplicationName("Qwen3-ASR")
    app.setApplicationDisplayName("Qwen3-ASR 语音转字幕")
    app.setOrganizationName("Qwen3ASR")
    app.setOrganizationDomain("local")
    app.setStyle("Fusion")
    app.setFont(theme.app_font())
    assets = asset_dir()
    icons.ensure_assets(assets)
    app.setStyleSheet(theme.stylesheet(assets))
    app.setWindowIcon(icons.app_icon())
    return app
