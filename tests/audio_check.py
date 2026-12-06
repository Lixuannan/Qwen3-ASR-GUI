"""Fast audio-layer checks that do not touch the ASR model.

Run with the interpreter that has mlx_qwen3_asr installed:

    python tests/audio_check.py
"""

from __future__ import annotations

import hashlib
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from asrgui import audio  # noqa: E402


def make_wav(path: Path, rate: int = 16000, channels: int = 1, seconds: float = 1.0) -> Path:
    frames = int(rate * seconds)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * frames * channels)
    return path


def digest(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def check_canonical_passthrough(tmp: Path) -> None:
    source = make_wav(tmp / "canonical.wav")
    assert abs(audio.probe_duration(source) - 1.0) < 0.05
    assert audio._wav_decodable(source)
    assert audio.convert_to_wav(source) == source, "canonical wav must not be re-encoded"


def check_resample_path(tmp: Path) -> None:
    if not shutil.which("afconvert"):
        print("skip resample check (no afconvert)")
        return
    source = make_wav(tmp / "44k.wav", rate=44100, seconds=1.0)
    before = digest(source)
    converted = audio.convert_to_wav(source)
    assert converted != source
    assert audio._wav_decodable(converted)
    header = audio._wav_header(converted)
    assert header is not None and header[1] == 1 and header[2] == 16000
    assert digest(source) == before, "original file must stay untouched"


def check_compressed_format(tmp: Path) -> None:
    if not shutil.which("afconvert"):
        print("skip compressed check (no afconvert)")
        return
    source = make_wav(tmp / "tone.wav")
    m4a = tmp / "tone.m4a"
    result = subprocess.run(
        ["afconvert", "-f", "m4af", "-d", "aac", str(source), str(m4a)],
        capture_output=True,
    )
    if result.returncode != 0 or not m4a.exists():
        print("skip compressed check (afconvert cannot encode aac)")
        return
    converted = audio.convert_to_wav(m4a)
    assert converted != m4a
    assert audio._wav_decodable(converted), "m4a must decode to a plain 16 kHz wav"


def check_unsupported(tmp: Path) -> None:
    bogus = tmp / "note.xyz"
    bogus.write_bytes(b"not audio")
    try:
        audio.convert_to_wav(bogus)
    except audio.AudioError:
        return
    raise AssertionError("unsupported file should raise AudioError")


def check_normalizer_handles_extensible(tmp: Path) -> None:
    """Extensible headers must be rewritten, not passed to ffmpeg."""
    rate, bits, channels = 16000, 16, 1
    block = channels * bits // 8
    payload = b"\x00\x00" * rate
    fmt = struct.pack("<HHIIHH", 0xFFFE, channels, rate, rate * block, block, bits)
    fmt += struct.pack("<HHI", 22, bits, 0)
    fmt += b"\x01\x00\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"
    body = (
        b"WAVEfmt "
        + struct.pack("<I", len(fmt))
        + fmt
        + b"data"
        + struct.pack("<I", len(payload))
        + payload
    )
    path = tmp / "extensible.wav"
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    before = digest(path)
    assert not audio._wav_decodable(path)
    converted = audio.convert_to_wav(path)
    assert converted != path, "must not rewrite the user's file in place"
    assert audio._wav_decodable(converted)
    assert audio._wav_header(converted)[0] == 1
    assert digest(path) == before


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="qwen3-asr-audio-"))
    try:
        check_canonical_passthrough(tmp)
        check_normalizer_handles_extensible(tmp)
        check_resample_path(tmp)
        check_compressed_format(tmp)
        check_unsupported(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("audio checks OK")


if __name__ == "__main__":
    main()
