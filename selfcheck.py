"""Self-checks used to validate a frozen .app bundle.

Run via the app entry point: ``Qwen3-ASR --self-test-<mode> [args] [--out file]``.
Each mode writes a JSON report to ``--out`` (and stdout) and returns 0 or 1.
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

TINY_REPO = "hf-internal-testing/tiny-random-LlamaForCausalLM"


def _report(payload: dict, out: str | None) -> int:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    print(text, flush=True)
    if out:
        Path(out).write_text(text + "\n", encoding="utf-8")
    return 0 if payload.get("ok") else 1


def _fail(exc: BaseException, out: str | None) -> int:
    return _report(
        {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(),
        },
        out,
    )


def _mode_info() -> dict:
    import mlx.core as mx

    if getattr(sys, "frozen", False):
        root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "mlx"
    else:
        root = Path(mx.__file__).resolve().parent
    try:
        import mlx_qwen3_asr

        package = Path(mlx_qwen3_asr.__file__).resolve().parent
    except Exception:  # noqa: BLE001
        package = Path(__file__).resolve().parent / "mlx_qwen3_asr"
    checks = {
        "metallib": root / "lib" / "mlx.metallib",
        "libmlx": root / "lib" / "libmlx.dylib",
        "libjaccl": root / "lib" / "libjaccl.dylib",
        "mel_filters": package / "assets" / "mel_filters.npz",
    }
    return {
        "ok": all(path.exists() for path in checks.values()),
        "frozen": bool(getattr(sys, "frozen", False)),
        "meipass": str(root),
        "python": sys.version.split()[0],
        "mlx": mx.__version__ if hasattr(mx, "__version__") else "unknown",
        "device": str(mx.default_device()),
        "files": {name: path.exists() for name, path in checks.items()},
    }


def _mode_ui(png: str | None, out: str | None) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from asrgui.bootstrap import create_app
    from asrgui.engine import MODEL_1_7B, model_cached

    app = create_app(["self-test-ui"])
    from asrgui.main_window import MainWindow

    window = MainWindow()
    window.show()
    for _ in range(5):
        app.processEvents()
    if png:
        window.grab().save(png)
    payload = {
        "ok": True,
        "png": png,
        "chip": window._chip_label.text(),
        "model_cached": model_cached(MODEL_1_7B),
        "files_in_list": len(window._order),
    }
    window._worker.shutdown()
    window._worker.wait(3000)
    window.close()
    return _report(payload, out)


def _mode_transcribe(audio: str | None, out: str | None) -> int:
    from mlx_qwen3_asr import load_audio, load_model, transcribe
    from mlx_qwen3_asr.forced_aligner import ForcedAligner
    from asrgui.engine import ALIGNER_MODEL, MODEL_1_7B, model_cached

    if not audio:
        raise SystemExit("--self-test-transcribe requires an audio path")
    started = time.time()
    wav = load_audio(audio)
    model, _config = load_model(MODEL_1_7B)
    aligner = None
    if model_cached(ALIGNER_MODEL):
        aligner = ForcedAligner(model_path=ALIGNER_MODEL)
    result = transcribe(
        wav,
        model=model,
        language=None,
        return_timestamps=aligner is not None,
        forced_aligner=aligner,
    )
    return _report(
        {
            "ok": bool(result.text.strip()),
            "text": result.text,
            "language": result.language,
            "segments": len(result.segments or []),
            "elapsed": round(time.time() - started, 2),
        },
        out,
    )


def _mode_download(out: str | None) -> int:
    import tempfile
    import threading

    os.environ.pop("NO_PROXY", None)
    os.environ.pop("no_proxy", None)
    if "HF_HOME" not in os.environ:
        home = tempfile.mkdtemp(prefix="qwen3asr-selfcheck-")
        os.environ["HF_HOME"] = home
        os.environ["HF_HUB_CACHE"] = str(Path(home) / "hub")
    from asrgui import engine

    events: list[dict] = []
    cancel = threading.Event()

    def on_progress(payload: dict) -> None:
        events.append(payload)
        if len(events) >= 2:
            cancel.set()

    cancelled = False
    try:
        engine.download_repo(TINY_REPO, on_progress=on_progress, cancel=cancel)
    except engine.Cancelled:
        cancelled = True

    resumed: list[dict] = []
    path = engine.download_repo(TINY_REPO, on_progress=resumed.append)
    percents = [round(event["percent"], 3) for event in resumed]
    return _report(
        {
            "ok": bool(percents) and percents[-1] > 0.99 and engine.model_cached(TINY_REPO),
            "cancel_respected": cancelled,
            "events_before_cancel": len(events),
            "resume_events": len(resumed),
            "percents_monotonic": percents == sorted(percents),
            "final_percent": percents[-1] if percents else None,
            "bytes": resumed[-1]["total"] if resumed else 0,
            "cache": str(path),
        },
        out,
    )


def run_self_test(argv: list[str]) -> int:
    mode = argv[1]
    out = None
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
    positional = [
        arg for arg in argv[2:] if not arg.startswith("--") and arg != out
    ]
    try:
        if mode == "--self-test-info":
            return _report(_mode_info(), out)
        if mode == "--self-test-ui":
            return _mode_ui(positional[0] if positional else None, out)
        if mode == "--self-test-transcribe":
            return _mode_transcribe(positional[0] if positional else None, out)
        if mode == "--self-test-download":
            return _mode_download(out)
        return _report({"ok": False, "error": f"unknown mode {mode}"}, out)
    except SystemExit as exc:
        return _report({"ok": False, "error": str(exc)}, out)
    except BaseException as exc:  # noqa: BLE001 - diagnostics for the bundle
        return _fail(exc, out)
