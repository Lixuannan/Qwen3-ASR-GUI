"""Offscreen UI check for the first-run download flow (no real network)."""

from __future__ import annotations

import os
import sys
import time
import wave
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

import asrgui.worker as worker_module  # noqa: E402
from asrgui import engine, icons, theme  # noqa: E402
from asrgui.main_window import MainWindow  # noqa: E402

APP = QApplication(sys.argv[:1])
APP.setStyle("Fusion")
APP.setFont(theme.app_font())
icons.ensure_assets(ROOT / "assets")
APP.setStyleSheet(theme.stylesheet(ROOT / "assets"))


def pump(app: QApplication, seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def wait_until(app: QApplication, predicate, timeout: float = 10.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return False


def media(kind: int) -> None:
    import wave as wave_module

    with wave_module.open(f"/tmp/dl_{kind}.wav", "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 16000)


def main() -> int:
    media(1)
    audio = Path("/tmp/dl_1.wav")

    real_cached = engine.model_cached
    # pretends only the ASR weights are missing, so the aligner dialog (a modal
    # QMessageBox) is never raised in the offscreen test
    engine.model_cached = lambda repo_id: (  # type: ignore[assignment]
        real_cached(repo_id) if repo_id == engine.ALIGNER_MODEL else False
    )
    calls: list[tuple] = []
    mode = {"value": "ok"}

    def fake_download(repo_id, *, on_progress=None, cancel=None):
        if mode["value"] == "fail":
            raise RuntimeError("boom")
        for index in range(1, 4):
            if cancel is not None and cancel.is_set():
                raise engine.Cancelled()
            if on_progress is not None:
                on_progress(
                    {
                        "event": "download",
                        "repo": repo_id,
                        "file": "model.safetensors",
                        "downloaded": index * 100,
                        "total": 400,
                        "percent": index / 4,
                        "rate": 1024.0,
                        "eta": 5.0,
                    }
                )
            time.sleep(0.03)
        return Path("/tmp/dl_fake_snapshot")

    worker_module.download_repo = fake_download  # type: ignore[assignment]
    worker_module.Worker.submit_transcribe = lambda self, *args: calls.append(args)  # type: ignore[assignment]

    window = MainWindow()
    window.show()
    window._add_paths([audio])
    pump(APP, 0.2)
    assert window._order, "file not added"

    # 1. start batch with missing weights -> download state
    window._start_batch()
    assert wait_until(APP, lambda: window._downloading, 3.0), "download not started"
    assert not window._run_btn.isEnabled()
    assert "下载" in window._run_btn.text()
    assert wait_until(APP, lambda: "下载" in window._hint_label.text(), 3.0)
    print("progress hint:", window._hint_label.text())
    assert wait_until(APP, lambda: bool(window._hint_label.text().count("%")), 3.0)

    # 2. download completes -> pending batch submitted
    assert wait_until(APP, lambda: not window._downloading, 5.0), "download did not finish"
    assert calls, "batch was not resumed after download"
    print("batch resumed with", len(calls), "jobs")
    window._worker.cancel()
    wait_until(APP, lambda: not window._busy, 3.0)

    # 3. cancel path
    window._downloading = False
    window._begin_download(["Qwen/Qwen3-ASR-1.7B"], "transcribe")
    assert wait_until(APP, lambda: num_events(window) > 0, 3.0)
    window._cancel_batch()
    assert wait_until(
        APP, lambda: "已取消" in window._hint_label.text(), 5.0
    ), window._hint_label.text()
    print("cancel hint:", window._hint_label.text())

    # 4. failure path
    window._busy = False  # the resumed batch was stubbed out, no item_done will arrive
    window._update_run_button()
    mode["value"] = "fail"
    window._begin_download(["Qwen/Qwen3-ASR-1.7B"], "transcribe")
    assert wait_until(
        APP, lambda: "下载失败" in window._hint_label.text(), 5.0
    ), window._hint_label.text()
    print("failure hint:", window._hint_label.text())
    assert window._run_btn.isEnabled()

    window._worker.shutdown()
    window._worker.wait(3000)
    window.close()
    print("download UI check OK")
    return 0


def num_events(window: MainWindow) -> int:
    return getattr(window, "_download_percent", 0)


if __name__ == "__main__":
    raise SystemExit(main())
