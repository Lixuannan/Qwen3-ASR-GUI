"""Generate assets/icon.icns from the in-app icon artwork.

Usage: ``python3.14 tools/make_icon.py`` (requires PySide6, macOS ``iconutil``).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import os  # noqa: E402

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402

from asrgui.iconart import render_app_icon  # noqa: E402

ICONSET = ROOT / "assets" / "icon.iconset"


def render(size: int) -> QImage:
    return render_app_icon(size)


def main() -> int:
    app = QGuiApplication(sys.argv[:1])  # noqa: F841 - needed for font/DPR support
    ICONSET.mkdir(parents=True, exist_ok=True)
    for size in (16, 32, 64, 128, 256, 512):
        render(size).save(str(ICONSET / f"icon_{size}x{size}.png"))
        render(size * 2).save(str(ICONSET / f"icon_{size}x{size}@2x.png"))
    icns = ROOT / "assets" / "icon.icns"
    subprocess.run(
        ["iconutil", "-c", "icns", str(ICONSET), "-o", str(icns)], check=True
    )
    print(f"wrote {icns} ({icns.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
