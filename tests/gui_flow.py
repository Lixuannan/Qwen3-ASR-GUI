"""Drive the real window offscreen: transcribe, then export SRT through the UI.

Usage:  QT_QPA_PLATFORM=offscreen python3.14 tests/gui_flow.py [audio]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication, QFileDialog  # noqa: E402

from asrgui import icons, theme  # noqa: E402
from asrgui.main_window import MainWindow  # noqa: E402


def pump(app: QApplication, seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def main() -> int:
    audios = [Path(arg) for arg in sys.argv[1:]] or [
        Path("/Users/meizhenchen/Documents/qwen3-asr/asr_zh.wav"),
        Path("/tmp/b2.wav"),
    ]
    outdir = ROOT / "tests" / "out"
    outdir.mkdir(parents=True, exist_ok=True)

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setFont(theme.app_font())
    icons.ensure_assets(ROOT / "assets")
    app.setStyleSheet(theme.stylesheet(ROOT / "assets"))

    window = MainWindow()
    window.resize(1024, 792)
    window.show()
    window._add_paths(audios)
    print(f"queued {len(audios)} file(s)")
    pump(app, 0.3)

    t0 = time.time()
    window._start_batch()
    deadline = time.time() + 300
    while window._busy and time.time() < deadline:
        pump(app, 0.1)
    took = time.time() - t0
    pump(app, 0.5)
    window.grab().save(str(ROOT / "tests" / "transcript.png"))

    text = window.editor.toPlainText().strip()
    print(f"transcribed in {took:.1f}s: {text!r}")
    item = window._current_item()
    assert text, "no transcript produced"
    done = [i for i in window._items.values() if i.status == "done"]
    assert len(done) == len(audios), f"only {len(done)}/{len(audios)} finished"
    for entry in done:
        assert entry.segments, f"{entry.name} has no timestamp segments"
        print(f"{entry.name}: {entry.text!r} ({len(entry.segments)} words, {entry.elapsed:.1f}s)")
    print(f"hint: {window._hint_label.toolTip()}")

    srt_path = outdir / "ui_export.srt"
    QFileDialog.getSaveFileName = staticmethod(  # type: ignore[assignment]
        lambda *args, **kwargs: (str(srt_path), "")
    )
    window._export("srt")
    pump(app, 0.5)
    assert srt_path.exists(), "SRT was not written"
    print(f"SRT {srt_path.stat().st_size} B")
    print(srt_path.read_text(encoding="utf-8")[:200])

    window._worker.shutdown()
    window._worker.wait(3000)
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
