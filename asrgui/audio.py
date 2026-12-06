"""Audio file helpers: format detection, duration probing and decoding.

The MLX runtime only decodes WAV natively; everything else needs ffmpeg. macOS
ships ``afconvert``, so unsupported files are transparently converted to a
16 kHz mono WAV in a cache directory before inference.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import struct
import subprocess
import tempfile
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

#: Container / codec suffixes we accept from the user.
AUDIO_SUFFIXES = {
    ".wav", ".mp3", ".m4a", ".aac", ".aiff", ".aif", ".flac", ".ogg", ".opus",
    ".wma", ".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi",
}

#: Extensions the MLX loader can open without an external converter.
_NATIVE_SUFFIXES = {".wav"}

FILE_FILTER = (
    "音频文件 (*.wav *.mp3 *.m4a *.aac *.aiff *.aif *.flac *.ogg *.opus "
    "*.wma *.mp4 *.m4v *.mov *.mkv *.webm);;所有文件 (*)"
)


class AudioError(Exception):
    """Raised when a file cannot be turned into something the engine reads."""


@dataclass
class AudioItem:
    path: Path
    duration: Optional[float] = None
    status: str = "pending"  # pending | running | done | error | cancelled
    error: str = ""
    result: object = None  # TranscriptionResult produced by the engine
    edited_text: str = field(default="", repr=False)
    elapsed: float = 0.0
    uid: int = 0

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def stem(self) -> str:
        return self.path.stem

    @property
    def text(self) -> str:
        if self.edited_text:
            return self.edited_text
        return getattr(self.result, "text", "") if self.result else ""

    @property
    def segments(self):
        return getattr(self.result, "segments", None) if self.result else None


def is_supported(path: Path) -> bool:
    return path.suffix.lower() in AUDIO_SUFFIXES


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None or seconds <= 0:
        return "--:--"
    total = int(round(seconds))
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


_AFINFO_DURATION = re.compile(r"estimated duration:\s*([0-9.]+)\s*sec")


def probe_duration(path: Path) -> Optional[float]:
    """Best-effort duration in seconds; never raises."""
    try:
        if path.suffix.lower() == ".wav":
            with wave.open(str(path), "rb") as wav:
                rate = wav.getframerate() or 1
                return wav.getnframes() / float(rate)
    except Exception:
        pass
    afinfo = shutil.which("afinfo")
    if afinfo:
        try:
            proc = subprocess.run(
                [afinfo, str(path)], capture_output=True, text=True, timeout=10
            )
            match = _AFINFO_DURATION.search(proc.stdout)
            if match:
                return float(match.group(1))
        except Exception:
            pass
    return None


def _cache_dir() -> Path:
    base = Path(tempfile.gettempdir()) / "qwen3-asr-gui"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _cache_key(path: Path) -> str:
    stat = path.stat()
    raw = f"{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _wav_header(path: Path) -> Optional[tuple[int, int, int, int, int]]:
    """(format, channels, sample_rate, bits, fmt_size) from a WAV header."""
    try:
        with path.open("rb") as handle:
            head = handle.read(65536)
    except OSError:
        return None
    if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        return None
    offset = 12
    fmt = None
    while offset + 8 <= len(head):
        chunk_id = head[offset : offset + 4]
        size = int.from_bytes(head[offset + 4 : offset + 8], "little")
        body = head[offset + 8 : offset + 8 + size]
        if chunk_id == b"fmt ":
            fmt = body
            break
        offset += 8 + size + (size & 1)
    if fmt is None or len(fmt) < 16:
        return None
    return (
        int.from_bytes(fmt[0:2], "little"),
        int.from_bytes(fmt[2:4], "little"),
        int.from_bytes(fmt[4:8], "little"),
        int.from_bytes(fmt[14:16], "little"),
        len(fmt),
    )


def _wav_decodable(path: Path) -> bool:
    """True when the bundled loader reads this WAV without ffmpeg."""
    header = _wav_header(path)
    if header is None:
        return False
    fmt, channels, rate, bits, _ = header
    if channels != 1 or rate != 16000:
        return False
    if fmt == 1:
        return bits in (8, 16, 24, 32)
    if fmt == 3:
        return bits in (32, 64)
    return False


def _rewrite_wav_bytes(data: bytes) -> Optional[bytes]:
    """Return canonical PCM/float WAV bytes, or None when unsupported."""
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    fmt = None
    payload = None
    offset = 12
    while offset + 8 <= len(data):
        chunk_id = data[offset : offset + 4]
        size = int.from_bytes(data[offset + 4 : offset + 8], "little")
        body = data[offset + 8 : offset + 8 + size]
        if chunk_id == b"fmt ":
            fmt = body
        elif chunk_id == b"data":
            payload = body
        offset += 8 + size + (size & 1)
    if fmt is None or payload is None or len(fmt) < 16:
        return None

    tag = int.from_bytes(fmt[0:2], "little")
    channels = int.from_bytes(fmt[2:4], "little")
    rate = int.from_bytes(fmt[4:8], "little")
    bits = int.from_bytes(fmt[14:16], "little")
    if tag == 0xFFFE:
        if len(fmt) < 26 or int.from_bytes(fmt[16:18], "little") < 22:
            return None
        tag = int.from_bytes(fmt[24:26], "little")
    if (tag == 1 and bits not in (8, 16, 24, 32)) or (
        tag == 3 and bits not in (32, 64)
    ):
        return None
    if channels < 1 or rate < 1:
        return None

    block_align = channels * bits // 8
    header = (
        b"RIFF"
        + struct.pack("<I", 36 + len(payload))
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, tag, channels, rate, rate * block_align, block_align, bits)
        + b"data"
        + struct.pack("<I", len(payload))
    )
    return header + payload


def _canonicalize_wav(path: Path) -> bool:
    """Rewrite an extensible-header WAV in place into plain PCM/float."""
    rewritten = _rewrite_wav_bytes(path.read_bytes())
    if rewritten is None:
        return False
    path.write_bytes(rewritten)
    return True


def convert_to_wav(path: Path) -> Path:
    """Return a WAV the engine's built-in reader can open without ffmpeg."""
    if not path.exists():
        raise AudioError(f"文件不存在：{path}")

    suffix = path.suffix.lower()
    if suffix in _NATIVE_SUFFIXES and _wav_decodable(path):
        return path

    target = _cache_dir() / f"{_cache_key(path)}_{path.stem[:24]}.wav"
    if target.exists() and target.stat().st_size > 44 and _wav_decodable(target):
        return target

    # A WAV with an extended header only needs a container rewrite; never touch
    # the user's original file, write the fixed copy into the cache instead.
    if suffix in _NATIVE_SUFFIXES:
        rewritten = _rewrite_wav_bytes(path.read_bytes())
        if rewritten is not None:
            target.write_bytes(rewritten)
            if _wav_decodable(target):
                return target
            target.unlink(missing_ok=True)

    afconvert = shutil.which("afconvert")
    if not afconvert:
        raise AudioError(
            "这种音频格式需要先转成 16 kHz WAV，但系统缺少 afconvert。"
            "请安装 ffmpeg（brew install ffmpeg）或改用 WAV 文件。"
        )
    command = [
        afconvert, "-f", "WAVE", "-d", "LEI16@16000", "-c", "1",
        str(path), str(target),
    ]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired as exc:
        raise AudioError("音频转码超时，请检查文件是否损坏。") from exc
    if proc.returncode != 0 or not target.exists():
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        hint = detail[-1] if detail else "未知错误"
        raise AudioError(f"无法解码该音频（{hint}）。请转换为 WAV 后重试。")

    if not _wav_decodable(target):
        _canonicalize_wav(target)
    if not _wav_decodable(target):
        raise AudioError("转码后的 WAV 格式不受支持，请转换为 16 kHz 单声道 WAV 后重试。")
    return target


def convert_to_wav(path: Path) -> Path:
    """Return a WAV the engine's built-in reader can open without ffmpeg."""
    if not path.exists():
        raise AudioError(f"文件不存在：{path}")

    if path.suffix.lower() in _NATIVE_SUFFIXES and _wav_decodable(path):
        return path

    target = _cache_dir() / f"{_cache_key(path)}_{path.stem[:24]}.wav"
    if target.exists() and target.stat().st_size > 44 and _wav_decodable(target):
        return target

    afconvert = shutil.which("afconvert")
    if not afconvert:
        raise AudioError(
            "这种音频格式需要先转成 16 kHz WAV，但系统缺少 afconvert。"
            "请安装 ffmpeg（brew install ffmpeg）或改用 WAV 文件。"
        )
    command = [
        afconvert, "-f", "WAVE", "-d", "LEI16@16000", "-c", "1",
        str(path), str(target),
    ]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired as exc:
        raise AudioError("音频转码超时，请检查文件是否损坏。") from exc
    if proc.returncode != 0 or not target.exists():
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        hint = detail[-1] if detail else "未知错误"
        raise AudioError(f"无法解码该音频（{hint}）。请转换为 WAV 后重试。")

    if not _wav_decodable(target):
        _canonicalize_wav(target)
    if not _wav_decodable(target):
        raise AudioError("转码后的 WAV 格式不受支持，请转换为 16 kHz 单声道 WAV 后重试。")
    return target


def reveal_in_finder(path: Path) -> None:
    """Best effort: show the exported file in Finder."""
    try:
        if path.exists():
            subprocess.Popen(["open", "-R", str(path)])
        else:
            subprocess.Popen(["open", str(path.parent)])
    except Exception:
        pass
