"""Background worker thread that owns the MLX engine.

All model loading and inference happens here; the UI only ever sees signals.
"""

from __future__ import annotations

import queue
import threading
import time
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QThread, Signal

from .audio import convert_to_wav
from .engine import AsrEngine, Cancelled, TranscribeOptions, download_repo


@dataclass(frozen=True)
class TranscribeJob:
    item_id: int
    source: Path
    options: TranscribeOptions


@dataclass(frozen=True)
class AlignJob:
    token: str
    source: Path
    text: str
    language: Optional[str]
    dtype: str


@dataclass(frozen=True)
class DownloadJob:
    purpose: str
    repo_ids: tuple[str, ...]


class Worker(QThread):
    """Serial job runner. Submit jobs, consume signals."""

    log = Signal(str)
    progress = Signal(int, object)          # item_id, raw progress payload
    item_started = Signal(int)
    item_done = Signal(int, object, float)  # item_id, TranscriptionResult, seconds
    item_failed = Signal(int, str, str)     # item_id, message, traceback
    item_cancelled = Signal(int)
    align_done = Signal(str, object, str)   # token, segments or None, error
    download_progress = Signal(str, object)  # purpose, payload
    download_done = Signal(str)              # purpose
    download_failed = Signal(str, str, str)  # purpose, message, traceback
    download_cancelled = Signal(str)         # purpose
    idle = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._jobs: "queue.Queue[object]" = queue.Queue()
        self._cancel = threading.Event()
        self._stop = False
        self._engine: Optional[AsrEngine] = None

    # -- public API (called from the GUI thread) ---------------------------
    def submit_transcribe(self, item_id: int, source: Path, options: TranscribeOptions) -> None:
        self._cancel.clear()
        self._jobs.put(TranscribeJob(item_id, Path(source), options))

    def submit_align(
        self, token: str, source: Path, text: str, language: Optional[str], dtype: str
    ) -> None:
        self._cancel.clear()
        self._jobs.put(AlignJob(token, Path(source), text, language, dtype))

    def submit_download(self, purpose: str, repo_ids: list[str]) -> None:
        self._cancel.clear()
        self._jobs.put(DownloadJob(purpose, tuple(repo_ids)))

    def cancel(self) -> None:
        self._cancel.set()

    def shutdown(self) -> None:
        self._stop = True
        self._cancel.set()
        self._jobs.put(None)

    # -- thread body -------------------------------------------------------
    def run(self) -> None:  # noqa: D401 - Qt entry point
        self._engine = AsrEngine(log=self.log.emit)
        while not self._stop:
            job = self._jobs.get()
            if job is None:
                break
            if isinstance(job, TranscribeJob):
                self._run_transcribe(job)
            elif isinstance(job, AlignJob):
                self._run_align(job)
            elif isinstance(job, DownloadJob):
                self._run_download(job)
            if self._jobs.empty():
                self.idle.emit()

    def _run_transcribe(self, job: TranscribeJob) -> None:
        if self._cancel.is_set():
            self.item_cancelled.emit(job.item_id)
            return
        started = time.time()
        self.item_started.emit(job.item_id)
        try:
            wav_path = convert_to_wav(job.source)
            if wav_path != job.source:
                self.log.emit(f"已转码为 WAV：{job.source.name}")
            result = self._engine.transcribe(  # type: ignore[union-attr]
                wav_path,
                job.options,
                on_progress=lambda payload: self.progress.emit(job.item_id, payload),
                cancel=self._cancel,
            )
        except Cancelled:
            self.item_cancelled.emit(job.item_id)
            return
        except Exception as exc:  # noqa: BLE001 - reported to the UI
            self.item_failed.emit(job.item_id, _human_error(exc), traceback.format_exc())
            return
        self.item_done.emit(job.item_id, result, time.time() - started)

    def _run_align(self, job: AlignJob) -> None:
        try:
            wav_path = convert_to_wav(job.source)
            segments = self._engine.align(  # type: ignore[union-attr]
                wav_path, job.text, job.language, dtype=job.dtype, cancel=self._cancel
            )
        except Cancelled:
            self.align_done.emit(job.token, None, "已取消")
            return
        except Exception as exc:  # noqa: BLE001
            self.align_done.emit(job.token, None, _human_error(exc))
            return
        self.align_done.emit(job.token, segments, "")

    def _run_download(self, job: DownloadJob) -> None:
        try:
            for repo_id in job.repo_ids:
                download_repo(
                    repo_id,
                    on_progress=lambda payload, purpose=job.purpose: self.download_progress.emit(
                        purpose, payload
                    ),
                    cancel=self._cancel,
                )
        except Cancelled:
            self.download_cancelled.emit(job.purpose)
            return
        except Exception as exc:  # noqa: BLE001 - surfaced in the UI
            self.download_failed.emit(job.purpose, _human_error(exc), traceback.format_exc())
            return
        self.download_done.emit(job.purpose)


def _human_error(exc: Exception) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    if "Invalid port" in text:
        return "网络代理配置异常（NO_PROXY 中的 [::1]），请从 run.sh 启动程序。"
    lowered = text.lower()
    if any(
        hint in lowered
        for hint in ("ssl", "connect", "timed out", "timeout", "dryrunerror", "cannot be performed")
    ):
        return "无法连接 Hugging Face（网络或代理异常），请检查网络后重试；已下载的部分会保留。"
    if "401" in text or "403" in text or "gated" in text.lower():
        return f"模型仓库访问被拒绝（可能需要同意许可或登录）：{text}"
    return text
