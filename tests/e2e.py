"""Headless end-to-end check: transcribe a real file and export every format.

Usage:  python3.14 tests/e2e.py <audio> [outdir]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from asrgui import engine, export  # noqa: E402
from asrgui.engine import AsrEngine, TranscribeOptions  # noqa: E402


def main() -> int:
    audio = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
        "/Users/meizhenchen/Documents/qwen3-asr/asr_zh.wav"
    )
    outdir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/tmp/qwen3_asr_e2e")
    outdir.mkdir(parents=True, exist_ok=True)

    options = TranscribeOptions(
        model_id=engine.MODEL_1_7B,
        dtype="float16",
        language=None,
        context="",
        max_new_tokens=None,
        timestamps=True,
    )
    asr = AsrEngine(log=lambda message: print("[engine]", message))
    started = time.time()
    result = asr.transcribe(audio, options)
    elapsed = time.time() - started
    print(f"text: {result.text!r}")
    print(f"language: {result.language}  segments: {len(result.segments or [])}  {elapsed:.1f}s")
    for segment in (result.segments or [])[:5]:
        print(f"  {segment['start']:.2f}-{segment['end']:.2f} {segment['text']}")

    for fmt in export.FORMATS:
        target = outdir / f"transcript{fmt.suffix}"
        export.write_export(
            fmt.key,
            target,
            text=result.text,
            language=result.language,
            segments=result.segments,
        )
        head = target.read_text(encoding="utf-8").splitlines()[:6]
        print(f"--- {fmt.label} ({target.stat().st_size} B) ---")
        for line in head:
            print(f"  {line}")

    srt = (outdir / "transcript.srt").read_text(encoding="utf-8")
    assert "-->" in srt, "SRT missing timestamps"
    assert any(c.isdigit() for c in srt.splitlines()[0]), "SRT missing index"
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
