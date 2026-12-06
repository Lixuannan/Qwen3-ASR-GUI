"""Inference engine around ``mlx_qwen3_asr``.

The engine is imported and used **only inside the worker thread** so that MLX
initialisation and the multi-gigabyte model load never block the UI.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

# huggingface_hub (httpx) chokes on the bracketed ``[::1]`` entries this shell
# puts in no_proxy: "httpx2.InvalidURL: Invalid port: ':1]'". Strip them before
# any network access so the first-run model download can succeed.
for _proxy_key in ("NO_PROXY", "no_proxy"):
    os.environ.pop(_proxy_key, None)


def _defuse_tqdm_mp_lock() -> None:
    """Keep tqdm from creating a multiprocessing lock.

    tqdm's global write lock wraps ``multiprocessing.RLock``, which spawns a
    ``resource_tracker`` child process.  Inside a frozen macOS bundle that
    child keeps the interpreter from finishing shutdown (``os.waitpid`` during
    finalization), so a finished download would leave the app hanging on quit.
    A thread lock is all this single-process GUI needs.
    """
    try:
        from tqdm.std import TqdmDefaultWriteLock
    except Exception:  # pragma: no cover - tqdm ships with huggingface_hub
        return

    def _no_mp_lock(cls) -> None:
        cls.mp_lock = None

    TqdmDefaultWriteLock.create_mp_lock = classmethod(_no_mp_lock)


_defuse_tqdm_mp_lock()

MODEL_1_7B = "Qwen/Qwen3-ASR-1.7B"
MODEL_0_6B = "Qwen/Qwen3-ASR-0.6B"
ALIGNER_MODEL = "Qwen/Qwen3-ForcedAligner-0.6B"

MODEL_CHOICES = (
    (MODEL_1_7B, "Qwen3-ASR-1.7B · 更准确（推荐）"),
    (MODEL_0_6B, "Qwen3-ASR-0.6B · 更轻快"),
)

#: Canonical prompt names accepted by the model, with Chinese labels.
LANGUAGE_CHOICES = (
    (None, "自动检测"),
    ("Chinese", "中文"),
    ("English", "英语"),
    ("Japanese", "日语"),
    ("Korean", "韩语"),
    ("French", "法语"),
    ("German", "德语"),
    ("Spanish", "西班牙语"),
    ("Italian", "意大利语"),
    ("Portuguese", "葡萄牙语"),
    ("Russian", "俄语"),
    ("Dutch", "荷兰语"),
    ("Arabic", "阿拉伯语"),
    ("Hindi", "印地语"),
    ("Turkish", "土耳其语"),
)

LANGUAGE_LABELS = {code: label for code, label in LANGUAGE_CHOICES}

DTYPE_CHOICES = (
    ("float16", "float16 · 推荐"),
    ("bfloat16", "bfloat16"),
    ("float32", "float32 · 最精确/最慢"),
)

MAX_TOKENS_CHOICES = (
    (None, "自动"),
    (128, "128 tokens"),
    (256, "256 tokens"),
    (512, "512 tokens"),
    (1024, "1024 tokens"),
    (2048, "2048 tokens"),
)

#: Files the ASR library needs from a Hub repository. Keep in sync with
#: ``mlx_qwen3_asr.load_models._resolve_path``.
MODEL_FILE_PATTERNS = ["*.json", "*.safetensors", "*.txt", "*.model"]

#: Rough sizes used in UI copy before the Hub reports real sizes.
MODEL_APPROX_BYTES = {
    MODEL_1_7B: 4_300_000_000,
    MODEL_0_6B: 1_500_000_000,
    ALIGNER_MODEL: 1_200_000_000,
}


class Cancelled(Exception):
    """Raised from the progress callback to abort the current job."""


@dataclass(frozen=True)
class TranscribeOptions:
    model_id: str = MODEL_1_7B
    dtype: str = "float16"
    language: Optional[str] = None
    context: str = ""
    max_new_tokens: Optional[int] = None
    timestamps: bool = True

    @property
    def model_key(self) -> tuple[str, str]:
        return (self.model_id, self.dtype)


def _hub_cache_root() -> Path:
    """Hugging Face cache root, honoring HF_HOME/HF_HUB_CACHE."""
    try:
        from huggingface_hub.constants import HF_HUB_CACHE

        return Path(HF_HUB_CACHE)
    except Exception:  # noqa: BLE001 - fall back to the default location
        return Path.home() / ".cache" / "huggingface" / "hub"


def hf_snapshot_dir(model_id: str) -> Path:
    return _hub_cache_root() / ("models--" + model_id.replace("/", "--"))


def model_cached(model_id: str) -> bool:
    """True when a usable snapshot for ``model_id`` is already on disk."""
    snapshots = hf_snapshot_dir(model_id) / "snapshots"
    if not snapshots.is_dir():
        return False
    for snapshot in snapshots.iterdir():
        if not snapshot.is_dir():
            continue
        if not (snapshot / "config.json").exists():
            continue
        weights = [p for p in snapshot.glob("*.safetensors") if p.stat().st_size > 0]
        if weights:
            return True
    return False


def aligner_cached() -> bool:
    return model_cached(ALIGNER_MODEL)


def repo_label(repo_id: str) -> str:
    """Human label for a Hub repository."""
    if repo_id == ALIGNER_MODEL:
        return "时间戳对齐模型"
    return repo_id.split("/")[-1]


def repo_sizes(repo_id: str) -> tuple[int, list[tuple[str, int, bool]]]:
    """Total bytes and (filename, bytes, cached) for the files we need.

    Uses a dry-run snapshot so the first-run dialog can show a real total
    before anything is downloaded.
    """
    from huggingface_hub import snapshot_download

    infos = snapshot_download(
        repo_id=repo_id,
        allow_patterns=MODEL_FILE_PATTERNS,
        dry_run=True,
        tqdm_class=_silent_tqdm(),
    )
    files = [
        (info.filename, int(getattr(info, "file_size", 0) or 0), bool(getattr(info, "is_cached", False)))
        for info in infos
    ]
    files = [entry for entry in files if entry[1] > 0]
    return sum(entry[1] for entry in files), files


def _silent_tqdm():
    from tqdm.auto import tqdm

    class _SilentTqdm(tqdm):
        def __init__(self, *args, **kwargs):
            kwargs["disable"] = True
            super().__init__(*args, **kwargs)

    return _SilentTqdm


class _ProgressMeter:
    """Aggregates per-file tqdm updates into one byte-level progress stream."""

    def __init__(self, repo_id: str, total: int, base: int, cancel, callback) -> None:
        self.repo_id = repo_id
        self.total = max(total, 1)
        self.done = min(base, total)
        self.base = self.done
        self.cancel = cancel
        self.callback = callback
        self.file = ""
        self.started = time.time()
        self._last_emit = 0.0
        self._sample_done = self.done
        self._sample_time = self.started
        self._rate = 0.0
        self._finished = False

    def add(self, count: int) -> None:
        if self.cancel is not None and self.cancel.is_set():
            raise Cancelled()
        if count <= 0:
            return
        self.done = min(self.total, self.done + int(count))
        self._emit()

    def start_file(self, name: str) -> None:
        self.file = name
        self._emit(force=True)
        if self.cancel is not None and self.cancel.is_set():
            raise Cancelled()

    def finish_file(self, size: int) -> None:
        # Prefer the known file size so dropped/rounded tqdm updates cannot
        # leave the bar short at the end of a file.
        self.base = min(self.total, max(self.base + size, self.done))
        self.done = self.base
        self._emit(force=True)

    def finish(self) -> None:
        self.done = self.total
        self._finished = True
        self._emit(force=True)

    def _emit(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_emit < 0.12:
            return
        self._last_emit = now
        elapsed = max(now - self._sample_time, 1e-6)
        instant = (self.done - self._sample_done) / elapsed
        if instant >= 0:
            self._rate = instant if self._rate <= 0 else 0.65 * self._rate + 0.35 * instant
        self._sample_done = self.done
        self._sample_time = now
        remaining = max(self.total - self.done, 0)
        eta = remaining / self._rate if self._rate > 1024 else 0.0
        if self.callback is not None:
            self.callback(
                {
                    "event": "download",
                    "repo": self.repo_id,
                    "file": self.file,
                    "downloaded": self.done,
                    "total": self.total,
                    "percent": self.done / self.total,
                    "rate": self._rate,
                    "eta": eta,
                    "finished": self._finished,
                }
            )


def _meter_tqdm(meter: _ProgressMeter):
    from tqdm.auto import tqdm

    class _MeterTqdm(tqdm):
        def __init__(self, *args, **kwargs):
            kwargs["disable"] = True
            super().__init__(*args, **kwargs)

        def update(self, n: int = 1):
            meter.add(n)
            return super().update(n)

    return _MeterTqdm


def download_repo(
    repo_id: str,
    *,
    on_progress: Optional[Callable[[dict], None]] = None,
    cancel: Optional[threading.Event] = None,
) -> Path:
    """Download the weights for ``repo_id`` into the Hugging Face cache.

    Files are fetched one by one so the GUI can show a single byte-accurate
    progress bar, and a set ``cancel`` flag aborts between chunks/frames
    (``hf_hub_download`` keeps the partial file, so a retry resumes).
    """
    from huggingface_hub import hf_hub_download

    total, files = repo_sizes(repo_id)
    if not files:
        raise RuntimeError(f"{repo_id} 没有可下载的权重文件")
    cached = sum(size for _name, size, is_cached in files if is_cached)
    meter = _ProgressMeter(repo_id, total, cached, cancel, on_progress)
    tqdm_class = _meter_tqdm(meter)
    snapshot_dir: Optional[Path] = None
    for filename, size, is_cached in files:
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        meter.start_file(filename)
        path = hf_hub_download(repo_id, filename, tqdm_class=tqdm_class)
        snapshot_dir = Path(path).parent
        if not is_cached:
            meter.finish_file(size)
        else:
            meter.base = min(meter.total, meter.base)
    meter.finish()
    if snapshot_dir is None:
        raise RuntimeError(f"{repo_id} 下载未返回任何文件")
    return snapshot_dir


class AsrEngine:
    """Keeps one model (and the forced aligner) resident across jobs."""

    def __init__(self, log: Optional[Callable[[str], None]] = None) -> None:
        self._log = log or (lambda _msg: None)
        self._mx: Any = None
        self._api: Any = None
        self._np: Any = None
        self._model: Any = None
        self._model_key: Optional[tuple[str, str]] = None
        self._aligner: Any = None
        self._aligner_dtype: Optional[str] = None

    # -- lazy imports ------------------------------------------------------
    def _load_api(self) -> None:
        if self._api is not None:
            return
        import mlx.core as mx
        import numpy as np
        import mlx_qwen3_asr as api

        self._mx, self._np, self._api = mx, np, api

    def _mx_dtype(self, name: str) -> Any:
        self._load_api()
        return {"float16": self._mx.float16, "bfloat16": self._mx.bfloat16, "float32": self._mx.float32}[name]

    # -- model lifecycle ---------------------------------------------------
    def ensure_model(self, options: TranscribeOptions) -> Any:
        key = options.model_key
        if self._model is not None and self._model_key == key:
            return self._model

        self._load_api()
        if self._model is not None:
            self._model = None
            self._mx.clear_cache()

        started = time.time()
        self._log(f"正在加载模型 {options.model_id.split('/')[-1]}…")
        model, _config = self._api.load_model(options.model_id, dtype=self._mx_dtype(options.dtype))
        self._model = model
        self._model_key = key
        self._log(f"模型已就绪 · 用时 {time.time() - started:.1f}s")
        return model

    def ensure_aligner(self, dtype: str) -> Any:
        self._load_api()
        if self._aligner is not None and self._aligner_dtype == dtype:
            return self._aligner
        if not aligner_cached():
            self._log("首次使用时间戳，正在下载对齐模型（约 1.2 GB）…")
        else:
            self._log("正在加载时间戳对齐模型…")
        from mlx_qwen3_asr.forced_aligner import ForcedAligner

        self._aligner = ForcedAligner(model_path=ALIGNER_MODEL, dtype=self._mx_dtype(dtype))
        self._aligner_dtype = dtype
        return self._aligner

    def release(self) -> None:
        if self._mx is None:
            return
        self._model = None
        self._aligner = None
        self._model_key = None
        self._mx.clear_cache()

    # -- inference ---------------------------------------------------------
    def transcribe(
        self,
        wav_path: Path,
        options: TranscribeOptions,
        *,
        on_progress: Optional[Callable[[dict], None]] = None,
        cancel: Optional[threading.Event] = None,
    ) -> Any:
        self._load_api()
        model = self.ensure_model(options)
        aligner = self.ensure_aligner(options.dtype) if options.timestamps else None

        def progress(payload: dict) -> None:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            if on_progress is not None:
                on_progress(payload)

        return self._api.transcribe(
            audio=str(wav_path),
            model=model,
            context=options.context.strip(),
            language=options.language or None,
            return_timestamps=bool(options.timestamps),
            forced_aligner=aligner,
            return_chunks=True,
            dtype=self._mx_dtype(options.dtype),
            max_new_tokens=options.max_new_tokens,
            verbose=False,
            on_progress=progress,
        )

    def align(
        self,
        wav_path: Path,
        text: str,
        language: Optional[str],
        *,
        dtype: str = "float16",
        cancel: Optional[threading.Event] = None,
    ) -> list[dict]:
        """Word-level timestamps for an existing transcript (no re-decoding)."""
        self._load_api()
        if not text.strip():
            raise ValueError("没有可对齐的文本，请先完成转写。")
        if cancel is not None and cancel.is_set():
            raise Cancelled()

        aligner = self.ensure_aligner(dtype)
        audio = self._np.asarray(self._api.load_audio(str(wav_path)), dtype=self._np.float32)
        lang = language or "Chinese"
        words = aligner.align(audio, text, lang)
        return [
            {
                "text": word.text,
                "start": float(getattr(word, "start_time", getattr(word, "start", 0.0))),
                "end": float(getattr(word, "end_time", getattr(word, "end", 0.0))),
            }
            for word in words
        ]
