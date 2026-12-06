"""Render the window offscreen so layout can be reviewed without a display.

Usage:  QT_QPA_PLATFORM=offscreen python3.14 tests/ui_snapshot.py [out.png]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from asrgui import icons, theme  # noqa: E402
from asrgui.main_window import MainWindow  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "tests" / "snapshot.png"
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(theme.app_font())
    icons.ensure_assets(ROOT / "assets")
    app.setStyleSheet(theme.stylesheet(ROOT / "assets"))

    window = MainWindow()
    window.resize(1024, 792)
    sample = Path("/Users/meizhenchen/Documents/qwen3-asr/asr_zh.wav")
    if sample.exists():
        window._add_paths([sample])
    window.show()
    for _ in range(6):
        app.processEvents()
    window.grab().save(str(out))
    print(f"saved {out}")
    window._worker.shutdown()
    window._worker.wait(3000)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
