"""Writing transcripts to disk in the formats the engine can produce."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

SUBTITLE_FORMATS = ("srt", "vtt")


class ExportError(Exception):
    """Raised when the requested export cannot be produced."""


@dataclass(frozen=True)
class ExportFormat:
    key: str
    label: str
    suffix: str
    filter: str
    needs_segments: bool = False


FORMATS = (
    ExportFormat("srt", "SRT 字幕", ".srt", "SubRip 字幕 (*.srt)", True),
    ExportFormat("vtt", "WebVTT 字幕", ".vtt", "WebVTT 字幕 (*.vtt)", True),
    ExportFormat("txt", "纯文本", ".txt", "文本文件 (*.txt)"),
    ExportFormat("json", "JSON（含时间戳）", ".json", "JSON 文件 (*.json)"),
)

FORMAT_BY_KEY = {fmt.key: fmt for fmt in FORMATS}


def _result(text: str, language: Optional[str], segments: Optional[Sequence[dict]]):
    """Build the engine's result tuple without importing MLX at module load."""
    from mlx_qwen3_asr import TranscriptionResult

    return TranscriptionResult(
        text=text,
        language=language or "unknown",
        segments=list(segments) if segments else None,
    )


def write_export(
    fmt: str,
    destination: Path,
    *,
    text: str,
    language: Optional[str],
    segments: Optional[Sequence[dict]] = None,
) -> Path:
    """Write ``text`` (and timestamps when available) to ``destination``."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not text.strip():
        raise ExportError("没有可导出的文本。")

    if fmt in SUBTITLE_FORMATS:
        if not segments:
            raise ExportError("该格式需要词级时间戳，请先生成时间戳。")
        from mlx_qwen3_asr.writers import write_srt, write_vtt

        writer = write_srt if fmt == "srt" else write_vtt
        writer(_result(text, language, segments), str(destination))
        return destination

    if fmt == "txt":
        destination.write_text(text.rstrip() + "\n", encoding="utf-8")
        return destination

    if fmt == "json":
        payload = {
            "text": text,
            "language": language or "unknown",
            "audio": None,
        }
        if segments:
            payload["segments"] = [
                {
                    "start": round(float(seg["start"]), 3),
                    "end": round(float(seg["end"]), 3),
                    "text": seg["text"],
                }
                for seg in segments
            ]
        destination.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return destination

    raise ExportError(f"不支持的导出格式：{fmt}")
