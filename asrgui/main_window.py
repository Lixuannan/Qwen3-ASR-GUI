"""Main window: import audio, tune inference, transcribe, export subtitles."""

from __future__ import annotations

import time
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QGuiApplication,
    QKeySequence,
    QShortcut,
    QTextBlockFormat,
    QTextCursor,
    QTextOption,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from . import audio, engine, export, icons, theme
from .audio import AudioItem, FILE_FILTER, is_supported
from .engine import TranscribeOptions
from .export import ExportFormat
from .widgets import (
    Card,
    DropZone,
    FileRow,
    RoundedComboBox,
    StatusDot,
    ToggleSwitch,
    field,
    make_rounded_popup,
    _url_paths,
)
from .worker import Worker


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Qwen3-ASR 语音转字幕")
        self.setWindowIcon(icons.app_icon())
        self.resize(1024, 792)
        self.setMinimumSize(920, 700)
        self.setAcceptDrops(True)

        self._settings = QSettings("Qwen3ASR", "GUI")
        self._items: dict[int, AudioItem] = {}
        self._rows: dict[int, FileRow] = {}
        self._order: list[int] = []
        self._current_uid: Optional[int] = None
        self._next_uid = 1
        self._busy = False
        self._align_busy = False
        self._downloading = False
        self._pending_batch: Optional[tuple[list[AudioItem], TranscribeOptions]] = None
        self._pending_align: Optional[tuple[AudioItem, ExportFormat, Path, str]] = None
        self._pending_jobs = 0
        self._batch_total = 0
        self._batch_done = 0
        self._batch_started = 0.0
        self._pending_exports: dict[str, tuple[ExportFormat, Path, int, str]] = {}
        self._suppress_edit = False
        self._last_dir = Path.home()

        self._worker = Worker(self)
        self._worker.log.connect(self._on_log)
        self._worker.item_started.connect(self._on_item_started)
        self._worker.progress.connect(self._on_progress)
        self._worker.item_done.connect(self._on_item_done)
        self._worker.item_failed.connect(self._on_item_failed)
        self._worker.item_cancelled.connect(self._on_item_cancelled)
        self._worker.align_done.connect(self._on_align_done)
        self._worker.download_progress.connect(self._on_download_progress)
        self._worker.download_done.connect(self._on_download_done)
        self._worker.download_failed.connect(self._on_download_failed)
        self._worker.download_cancelled.connect(self._on_download_cancelled)
        self._worker.start()

        self._build_ui()
        self._install_shortcuts()
        self._restore_settings()
        self._refresh_list_state()
        self._refresh_model_chip()
        self._hint(self._initial_hint())

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(20, 16, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(self._build_header())
        outer.addWidget(self._build_audio_card())
        outer.addWidget(self._build_params_card())
        outer.addWidget(self._build_result_card(), 1)

    def _build_header(self) -> QWidget:
        header = QWidget()
        row = QHBoxLayout(header)
        row.setContentsMargins(2, 0, 2, 2)
        row.setSpacing(12)

        logo = QLabel()
        logo.setPixmap(icons.app_icon().pixmap(38, 38))
        logo.setFixedSize(38, 38)
        row.addWidget(logo)

        titles = QVBoxLayout()
        titles.setSpacing(1)
        title = QLabel("Qwen3-ASR 语音转字幕")
        title.setObjectName("AppTitle")
        subtitle = QLabel("本地 MLX 推理 · 音频不出本机 · 支持 SRT / VTT 字幕导出")
        subtitle.setObjectName("AppSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        row.addLayout(titles)
        row.addStretch(1)

        chip = QFrame()
        chip.setObjectName("StatusChip")
        chip_row = QHBoxLayout(chip)
        chip_row.setContentsMargins(12, 6, 14, 6)
        chip_row.setSpacing(7)
        self._chip_dot = StatusDot("pending", 7)
        self._chip_label = QLabel("模型就绪")
        self._chip_label.setObjectName("Hint")
        chip_row.addWidget(self._chip_dot)
        chip_row.addWidget(self._chip_label)
        row.addWidget(chip)
        return header

    def _build_audio_card(self) -> QWidget:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 12, 18, 14)
        layout.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel("音频文件")
        title.setObjectName("SectionTitle")
        head.addWidget(title)
        self._count_label = QLabel("")
        self._count_label.setObjectName("HintFaint")
        head.addWidget(self._count_label)
        head.addStretch(1)
        self._add_btn = QPushButton("＋ 添加文件")
        self._add_btn.setObjectName("Ghost")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.clicked.connect(self._pick_files)
        head.addWidget(self._add_btn)
        self._clear_btn = QPushButton("清空")
        self._clear_btn.setObjectName("Ghost")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.clicked.connect(self._clear_files)
        head.addWidget(self._clear_btn)
        layout.addLayout(head)

        self._drop_zone = DropZone()
        self._drop_zone.clicked.connect(self._pick_files)
        self._drop_zone.files_dropped.connect(self._add_paths)
        layout.addWidget(self._drop_zone)

        self._list_scroll = QScrollArea()
        self._list_scroll.setWidgetResizable(True)
        self._list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list_scroll.setMaximumHeight(116)
        self._list_scroll.setMinimumHeight(0)
        self._list_scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        inner = QWidget()
        self._list_layout = QVBoxLayout(inner)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(4)
        self._list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._list_scroll.setWidget(inner)
        self._list_scroll.setVisible(False)
        layout.addWidget(self._list_scroll)
        return card

    def _build_params_card(self) -> QWidget:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 12, 18, 14)
        layout.setSpacing(10)

        title = QLabel("推理参数")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        grid = QHBoxLayout()
        grid.setSpacing(12)
        self.model_combo = RoundedComboBox()
        for model_id, label in engine.MODEL_CHOICES:
            self.model_combo.addItem(label, model_id)
        self.model_combo.currentIndexChanged.connect(self._refresh_model_chip)

        self.lang_combo = RoundedComboBox()
        for code, label in engine.LANGUAGE_CHOICES:
            self.lang_combo.addItem(label, code)

        self.dtype_combo = RoundedComboBox()
        for value, label in engine.DTYPE_CHOICES:
            self.dtype_combo.addItem(label, value)

        self.maxtok_combo = RoundedComboBox()
        for value, label in engine.MAX_TOKENS_CHOICES:
            self.maxtok_combo.addItem(label, value)

        grid.addWidget(field("模型", self.model_combo), 1)
        grid.addWidget(field("语言", self.lang_combo), 1)
        grid.addWidget(field("精度", self.dtype_combo), 1)
        grid.addWidget(field("单段最大生成长度", self.maxtok_combo), 1)
        layout.addLayout(grid)

        bottom = QHBoxLayout()
        bottom.setSpacing(12)
        self.context_edit = QLineEdit()
        self.context_edit.setPlaceholderText("领域词汇，用空格分隔，例如：交易 停滞 期货")
        self.context_edit.setClearButtonEnabled(True)
        ctx = field("上下文提示（可选）", self.context_edit)
        bottom.addWidget(ctx, 3)

        switch_box = QWidget()
        switch_layout = QVBoxLayout(switch_box)
        switch_layout.setContentsMargins(0, 0, 0, 0)
        switch_layout.setSpacing(5)
        caption = QLabel("词级时间戳")
        caption.setObjectName("FieldLabel")
        switch_layout.addWidget(caption)
        switch_row = QHBoxLayout()
        switch_row.setSpacing(8)
        self.timestamp_switch = ToggleSwitch()
        self.timestamp_switch.setChecked(True)
        self.timestamp_switch.setToolTip("导出 SRT / VTT 需要词级时间戳")
        switch_hint = QLabel("导出字幕需要")
        switch_hint.setObjectName("HintFaint")
        switch_row.addWidget(self.timestamp_switch)
        switch_row.addWidget(switch_hint)
        switch_row.addStretch(1)
        switch_layout.addLayout(switch_row)
        bottom.addWidget(switch_box, 2)
        layout.addLayout(bottom)
        return card

    def _build_result_card(self) -> QWidget:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel("转写结果")
        title.setObjectName("SectionTitle")
        head.addWidget(title)
        self._meta_label = QLabel("尚未转写")
        self._meta_label.setObjectName("HintFaint")
        head.addWidget(self._meta_label)
        head.addStretch(1)

        self._copy_btn = QPushButton("复制文本")
        self._copy_btn.setObjectName("Ghost")
        self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_btn.setIcon(icons.icon("copy", theme.TEXT_MUTED, 15))
        self._copy_btn.clicked.connect(self._copy_text)
        head.addWidget(self._copy_btn)
        layout.addLayout(head)

        self.editor = QPlainTextEdit()
        self.editor.setObjectName("Transcript")
        self.editor.setFrameShape(QFrame.Shape.NoFrame)
        self.editor.setPlaceholderText(
            "转写结果会显示在这里，可以直接修改后再导出。\n\n"
            "1. 拖入或选择音频文件\n2. 按需调整推理参数\n3. 点击「开始转写」"
        )
        self.editor.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.editor.setMinimumHeight(150)
        self.editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.editor.textChanged.connect(self._on_editor_changed)
        layout.addWidget(self.editor, 1)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setTextVisible(False)
        self._progress.setVisible(False)
        layout.addWidget(self._progress)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self._hint_label = QLabel("就绪")
        self._hint_label.setObjectName("Hint")
        self._hint_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        foot.addWidget(self._hint_label, 1)

        self._cancel_btn = QPushButton("取消")
        self._cancel_btn.setObjectName("Ghost")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self._cancel_batch)
        self._cancel_btn.setVisible(False)
        foot.addWidget(self._cancel_btn)

        self._more_btn = QToolButton()
        self._more_btn.setText("导出 ▾")
        self._more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._more_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self._more_btn)
        make_rounded_popup(menu)
        for fmt in export.FORMATS:
            if fmt.key == "srt":
                continue
            action = QAction(f"{fmt.label}", menu)
            action.triggered.connect(lambda _=False, key=fmt.key: self._export(key))
            menu.addAction(action)
        self._more_btn.setMenu(menu)
        foot.addWidget(self._more_btn)

        self._srt_btn = QPushButton("导出 SRT")
        self._srt_btn.setIcon(icons.icon("download", theme.TEXT, 16))
        self._srt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._srt_btn.clicked.connect(lambda: self._export("srt"))
        foot.addWidget(self._srt_btn)

        self._run_btn = QPushButton("开始转写")
        self._run_btn.setObjectName("Primary")
        self._run_btn.setIcon(icons.icon("play", "#FFFFFF", 14))
        self._run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._run_btn.setMinimumWidth(118)
        self._run_btn.clicked.connect(self._start_batch)
        foot.addWidget(self._run_btn)
        layout.addLayout(foot)
        return card

    def _install_shortcuts(self) -> None:
        for keys, slot in (
            (QKeySequence.StandardKey.Open, self._pick_files),
            (QKeySequence.StandardKey.Save, lambda: self._export("srt")),
            (QKeySequence("Ctrl+Return"), self._start_batch),
            (QKeySequence("Meta+Return"), self._start_batch),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(slot)

    # --------------------------------------------------------------- files
    def _pick_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择音频文件", str(self._last_dir), FILE_FILTER
        )
        if paths:
            self._last_dir = Path(paths[0]).parent
            self._add_paths([Path(p) for p in paths])

    def _add_paths(self, paths: list[Path]) -> None:
        if self._busy or self._align_busy:
            self._hint("正在处理中，请稍候…")
            return
        added = 0
        for path in paths:
            path = Path(path)
            if not is_supported(path):
                self._hint(f"不支持的格式：{path.name}", "error")
                continue
            if any(item.path == path for item in self._items.values()):
                continue
            item = AudioItem(
                path=path,
                duration=audio.probe_duration(path),
                uid=self._next_uid,
            )
            self._next_uid += 1
            self._items[item.uid] = item
            self._order.append(item.uid)
            row = FileRow(item)
            row.clicked.connect(self._on_row_clicked)
            row.removed.connect(self._on_row_removed)
            self._rows[item.uid] = row
            self._list_layout.addWidget(row)
            added += 1
        if added:
            self._last_dir = paths[0].parent
            self._refresh_list_state()
            if self._current_uid is None:
                self._select(self._order[0])
            self._hint(f"已添加 {added} 个文件")

    def _on_row_clicked(self, row: FileRow) -> None:
        self._select(row.item.uid)

    def _on_row_removed(self, row: FileRow) -> None:
        if row.item.status == "running":
            self._hint("该文件正在转写，无法移除", "error")
            return
        uid = row.item.uid
        self._list_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        self._rows.pop(uid, None)
        self._items.pop(uid, None)
        if uid in self._order:
            self._order.remove(uid)
        if self._current_uid == uid:
            self._current_uid = None
            if self._order:
                self._select(self._order[0])
            else:
                self._clear_editor()
        self._refresh_list_state()

    def _clear_files(self) -> None:
        if self._busy or self._align_busy:
            return
        for uid in list(self._order):
            row = self._rows.pop(uid, None)
            if row is not None:
                self._list_layout.removeWidget(row)
                row.setParent(None)
                row.deleteLater()
            self._items.pop(uid, None)
        self._order.clear()
        self._current_uid = None
        self._clear_editor()
        self._refresh_list_state()
        self._hint("已清空文件列表")

    def _refresh_list_state(self) -> None:
        count = len(self._order)
        self._list_scroll.setVisible(count > 0)
        self._count_label.setText(f"共 {count} 个" if count else "尚未添加")
        self._clear_btn.setEnabled(count > 0 and not self._busy)
        self._add_btn.setEnabled(not self._busy and not self._align_busy and not self._downloading)
        self._update_run_button()

    def _select(self, uid: int) -> None:
        item = self._items.get(uid)
        if item is None:
            return
        self._current_uid = uid
        for row in self._rows.values():
            row.set_selected(row.item.uid == uid)
        self._suppress_edit = True
        self.editor.setPlainText(item.text)
        self._suppress_edit = False
        self._apply_line_height()
        self._update_meta()
        self._update_actions()

    def _clear_editor(self) -> None:
        self._suppress_edit = True
        self.editor.clear()
        self._suppress_edit = False
        self._meta_label.setText("尚未转写")
        self._update_actions()

    def _current_item(self) -> Optional[AudioItem]:
        if self._current_uid is None:
            return None
        return self._items.get(self._current_uid)

    def _on_editor_changed(self) -> None:
        if self._suppress_edit:
            return
        item = self._current_item()
        if item is not None:
            item.edited_text = self.editor.toPlainText()
        self._update_actions()

    # --------------------------------------------------------------- state
    def _update_meta(self) -> None:
        item = self._current_item()
        if item is None or not item.text:
            self._meta_label.setText("尚未转写" if item is None else "尚无结果")
            return
        parts = []
        language = getattr(item.result, "language", "") if item.result else ""
        if language:
            parts.append(engine.LANGUAGE_LABELS.get(language, language))
        parts.append(audio.format_duration(item.duration))
        if item.elapsed:
            parts.append(f"用时 {item.elapsed:.1f}s")
        self._meta_label.setText(" · ".join(parts))

    def _update_actions(self) -> None:
        has_text = bool(self.editor.toPlainText().strip())
        idle = not self._busy and not self._align_busy and not self._downloading
        self._srt_btn.setEnabled(has_text and idle)
        self._more_btn.setEnabled(has_text and idle)
        self._copy_btn.setEnabled(has_text)

    def _update_run_button(self) -> None:
        if self._downloading:
            self._run_btn.setEnabled(False)
            self._run_btn.setText("正在下载模型…")
            return
        if self._busy or self._align_busy:
            self._run_btn.setEnabled(False)
            return
        self._run_btn.setEnabled(bool(self._order))
        if self._order and all(item.status == "done" for item in self._items.values()):
            self._run_btn.setText("重新转写")
        else:
            self._run_btn.setText("开始转写")

    def _set_controls_enabled(self, enabled: bool) -> None:
        for widget in (
            self.model_combo, self.lang_combo, self.dtype_combo,
            self.maxtok_combo, self.context_edit, self.timestamp_switch,
        ):
            widget.setEnabled(enabled)
        self._add_btn.setEnabled(enabled)
        self._clear_btn.setEnabled(enabled and bool(self._order))
        for row in self._rows.values():
            row.remove_btn.setEnabled(enabled)
        self._update_actions()
        self._update_run_button()

    def _refresh_model_chip(self) -> None:
        if self._downloading:
            self._chip_dot.set_status("running")
            percent = getattr(self, "_download_percent", 0)
            self._chip_label.setText(f"下载模型 {percent}%" if percent else "准备下载")
            self._chip_label.setToolTip("首次使用需要联网下载模型权重")
            return
        if self._busy:
            self._chip_dot.set_status("running")
            self._chip_label.setText("推理中")
            return
        model_id = self.model_combo.currentData()
        cached = engine.model_cached(model_id)
        self._chip_dot.set_status("done" if cached else "cancelled")
        self._chip_label.setText("模型就绪" if cached else "模型未下载")
        self._chip_label.setToolTip(
            "模型权重已在本地，可直接转写"
            if cached
            else "首次转写时自动从 Hugging Face 下载（1.7B 约 4.3 GB），需要联网"
        )

    def _initial_hint(self) -> str:
        cached = engine.model_cached(self.model_combo.currentData())
        if cached:
            return "就绪 · 首次加载模型约需 5 秒"
        return "首次转写会自动下载 1.7B 模型（约 4.3 GB），请保持联网，可随时取消"

    def _hint(self, text: str, level: str = "info") -> None:
        colors = {
            "info": theme.TEXT_MUTED,
            "success": theme.SUCCESS,
            "error": theme.DANGER,
            "accent": theme.ACCENT,
        }
        self._hint_label.setStyleSheet(f"color:{colors.get(level, theme.TEXT_MUTED)};")
        self._hint_label.setToolTip(text)
        metrics = self._hint_label.fontMetrics()
        width = max(120, self._hint_label.width())
        self._hint_label.setText(metrics.elidedText(text, Qt.TextElideMode.ElideRight, width))

    def _apply_line_height(self) -> None:
        cursor = QTextCursor(self.editor.document())
        cursor.select(QTextCursor.SelectionType.Document)
        block = QTextBlockFormat()
        block.setLineHeight(168, 1)  # 1 == proportional height
        cursor.mergeBlockFormat(block)

    # ---------------------------------------------------------- transcribe
    def _options(self) -> TranscribeOptions:
        return TranscribeOptions(
            model_id=self.model_combo.currentData(),
            dtype=self.dtype_combo.currentData(),
            language=self.lang_combo.currentData(),
            context=self.context_edit.text().strip(),
            max_new_tokens=self.maxtok_combo.currentData(),
            timestamps=self.timestamp_switch.isChecked(),
        )

    def _start_batch(self) -> None:
        if self._busy or self._align_busy or self._downloading:
            return
        if not self._order:
            self._hint("请先导入音频文件", "error")
            return
        targets = [
            self._items[uid] for uid in self._order if self._items[uid].status != "done"
        ]
        if not targets:  # everything is already done → start over
            targets = [self._items[uid] for uid in self._order]
        options = self._options()
        if options.timestamps and not engine.aligner_cached():
            if not self._confirm_aligner_download():
                self.timestamp_switch.setChecked(False)
                options = self._options()

        missing = [repo for repo in self._needed_repos(options) if not engine.model_cached(repo)]
        if missing:
            self._pending_batch = (targets, options)
            self._begin_download(missing, "transcribe")
            return
        self._run_batch(targets, options)

    @staticmethod
    def _needed_repos(options: TranscribeOptions) -> list[str]:
        repos = [options.model_id]
        if options.timestamps:
            repos.append(engine.ALIGNER_MODEL)
        return repos

    def _run_batch(self, targets: list[AudioItem], options: TranscribeOptions) -> None:
        self._busy = True
        self._batch_total = len(targets)
        self._batch_done = 0
        self._batch_started = time.time()
        self._pending_jobs = len(targets)
        for item in targets:
            item.error = ""
            item.status = "pending"
            self._rows[item.uid].set_status("pending")
            self._worker.submit_transcribe(item.uid, item.path, options)

        self._set_controls_enabled(False)
        self._cancel_btn.setVisible(True)
        self._cancel_btn.setEnabled(True)
        self._progress.setRange(0, 0)
        self._progress.setVisible(True)
        self._refresh_model_chip()
        self._hint(f"正在准备 {len(targets)} 个文件…", "accent")

    def _confirm_aligner_download(self) -> bool:
        answer = QMessageBox.question(
            self,
            "需要下载对齐模型",
            "词级时间戳需要 Qwen3-ForcedAligner-0.6B（约 1.2 GB），当前尚未下载。\n\n"
            "选择「是」先下载再转写；选择「否」则先只输出文本，导出字幕时再生成时间戳。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _cancel_batch(self) -> None:
        if self._downloading:
            self._worker.cancel()
            self._cancel_btn.setEnabled(False)
            self._hint("正在取消下载…", "accent")
            return
        if not self._busy:
            return
        self._worker.cancel()
        self._cancel_btn.setEnabled(False)
        self._hint("正在取消…", "accent")

    # -------------------------------------------------------------- download
    def _begin_download(self, repo_ids: list[str], purpose: str) -> None:
        self._downloading = True
        self._download_repos = list(repo_ids)
        self._download_percent = 0
        self._set_controls_enabled(False)
        self._cancel_btn.setVisible(True)
        self._cancel_btn.setEnabled(True)
        self._progress.setRange(0, 1000)
        self._progress.setValue(0)
        self._progress.setVisible(True)
        self._refresh_model_chip()
        label = "、".join(engine.repo_label(repo) for repo in repo_ids)
        self._hint(f"正在下载{label}，首次使用需要联网…", "accent")
        self._worker.submit_download(purpose, list(repo_ids))

    def _download_label(self) -> str:
        repos = getattr(self, "_download_repos", [])
        return "、".join(engine.repo_label(repo) for repo in repos) or "模型权重"

    def _on_download_progress(self, purpose: str, payload: object) -> None:
        if not isinstance(payload, dict) or payload.get("event") != "download":
            return
        percent = float(payload.get("percent", 0.0) or 0.0)
        downloaded = int(payload.get("downloaded", 0) or 0)
        total = int(payload.get("total", 0) or 0)
        rate = float(payload.get("rate", 0.0) or 0.0)
        eta = float(payload.get("eta", 0.0) or 0.0)
        self._download_percent = int(percent * 100)
        self._progress.setRange(0, 1000)
        self._progress.setValue(int(percent * 1000))
        self._chip_dot.set_status("running")
        self._chip_label.setText(f"下载模型 {self._download_percent}%")
        parts = [f"正在下载{self._download_label()}", f"{self._download_percent}%"]
        parts.append(f"{_format_bytes(downloaded)} / {_format_bytes(total)}")
        if rate > 1024:
            parts.append(f"{rate / 1_048_576:.1f} MB/s")
        if eta > 0:
            parts.append(f"剩余 {_format_eta(eta)}")
        self._hint(" · ".join(parts), "accent")

    def _on_download_done(self, purpose: str) -> None:
        self._downloading = False
        self._refresh_model_chip()
        self._progress.setVisible(False)
        if purpose == "transcribe":
            pending = self._pending_batch
            self._pending_batch = None
            if pending is not None:
                self._progress.setVisible(True)
                self._run_batch(*pending)
                return
        elif purpose == "align":
            pending_align = self._pending_align
            self._pending_align = None
            if pending_align is not None:
                self._start_align(*pending_align)
                return
        self._set_controls_enabled(True)
        self._refresh_list_state()
        self._hint("模型下载完成", "success")

    def _on_download_failed(self, purpose: str, message: str, detail: str) -> None:
        self._downloading = False
        self._pending_batch = None
        self._pending_align = None
        self._progress.setVisible(False)
        self._set_controls_enabled(True)
        self._refresh_list_state()
        self._refresh_model_chip()
        self._hint(f"模型下载失败：{message}", "error")
        self._hint_label.setToolTip(detail or message)

    def _on_download_cancelled(self, purpose: str) -> None:
        self._downloading = False
        self._pending_batch = None
        self._pending_align = None
        self._progress.setVisible(False)
        self._set_controls_enabled(True)
        self._refresh_list_state()
        self._refresh_model_chip()
        self._hint("已取消下载，已下载的部分会保留，下次继续", "error")

    def _on_log(self, message: str) -> None:
        if self._busy or self._align_busy:
            self._hint(message, "accent")

    def _on_item_started(self, uid: int) -> None:
        item = self._items.get(uid)
        if item is None:
            return
        row = self._rows.get(uid)
        if row is not None:
            row.set_status("running")
        if self._batch_total > 1:
            self._hint(f"正在转写 {item.name} · 第 {self._batch_done + 1}/{self._batch_total} 个", "accent")
        else:
            self._hint(f"正在转写 {item.name}…", "accent")

    def _on_progress(self, uid: int, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        event = str(payload.get("event", ""))
        if event == "chunks_prepared":
            self._progress.setRange(0, 1000)
            self._progress.setValue(0)
            return
        if event not in {"chunk_started", "chunk_completed", "completed"}:
            return
        fraction = float(payload.get("progress", 0.0) or 0.0)
        self._progress.setRange(0, 1000)
        self._progress.setValue(int(fraction * 1000))
        total_chunks = int(payload.get("total_chunks", 1) or 1)
        chunk_index = int(payload.get("chunk_index", 0) or 0)
        text = f"转写中 {int(fraction * 100)}%"
        if total_chunks > 1:
            text += f" · 分段 {chunk_index}/{total_chunks}"
        if self._batch_total > 1:
            text += f" · 第 {self._batch_done + 1}/{self._batch_total} 个文件"
        self._hint(text, "accent")

    def _on_item_done(self, uid: int, result: object, elapsed: float) -> None:
        item = self._items.get(uid)
        if item is None:
            return
        item.result = result
        item.elapsed = elapsed
        item.edited_text = getattr(result, "text", "") or ""
        item.status = "done"
        row = self._rows.get(uid)
        if row is not None:
            row.set_status("done")
        self._pending_jobs = max(0, self._pending_jobs - 1)
        self._batch_done += 1
        current = self._current_item()
        if current is None or not current.text:
            self._select(uid)
        elif current.uid == uid:
            self._select(uid)
        self._update_meta()
        if self._pending_jobs == 0:
            self._finish_batch()
        else:
            self._hint(
                f"已完成 {self._batch_done}/{self._batch_total} 个文件 · "
                f"{len(item.text)} 字 · 用时 {elapsed:.1f}s",
                "success",
            )

    def _on_item_failed(self, uid: int, message: str, detail: str) -> None:
        item = self._items.get(uid)
        if item is None:
            return
        item.status = "error"
        item.error = message
        row = self._rows.get(uid)
        if row is not None:
            row.set_status("error")
            row.setToolTip(detail or message)
        self._pending_jobs = max(0, self._pending_jobs - 1)
        self._batch_done += 1
        self._hint(f"转写失败：{message}", "error")
        self._hint_label.setToolTip(detail or message)
        if self._pending_jobs == 0:
            self._finish_batch()

    def _on_item_cancelled(self, uid: int) -> None:
        item = self._items.get(uid)
        if item is not None:
            item.status = "cancelled"
            row = self._rows.get(uid)
            if row is not None:
                row.set_status("cancelled")
        self._pending_jobs = max(0, self._pending_jobs - 1)
        if self._pending_jobs == 0:
            self._finish_batch(cancelled=True)

    def _finish_batch(self, cancelled: bool = False) -> None:
        self._busy = False
        self._cancel_btn.setVisible(False)
        self._set_controls_enabled(True)
        self._refresh_model_chip()
        self._refresh_list_state()
        self._update_meta()
        if cancelled:
            self._hint("已取消", "error")
        else:
            done = sum(1 for item in self._items.values() if item.status == "done")
            failed = sum(1 for item in self._items.values() if item.status == "error")
            seconds = time.time() - self._batch_started
            parts = [f"完成 {done} 个文件", f"总用时 {seconds:.1f}s"]
            if failed:
                parts.append(f"{failed} 个失败")
            self._hint(" · ".join(parts), "success" if not failed else "error")
        QTimer.singleShot(600, lambda: self._progress.setVisible(False))

    # --------------------------------------------------------------- align
    def _on_align_done(self, token: str, segments: object, error: str) -> None:
        self._align_busy = False
        self._progress.setVisible(False)
        self._progress.setRange(0, 100)
        self._set_controls_enabled(True)
        self._refresh_list_state()
        entry = self._pending_exports.pop(token, None)
        if entry is None:
            if error:
                self._hint(f"生成时间戳失败：{error}", "error")
            return
        fmt, path, uid, text = entry
        item = self._items.get(uid)
        if error or not segments:
            self._hint(f"生成时间戳失败：{error or '没有对齐结果'}", "error")
            return
        if item is not None and item.result is not None:
            item.result = replace(item.result, segments=list(segments))  # type: ignore[arg-type]
        self._write_export(fmt, path, text, item)

    def _generate_timestamps(self, item: AudioItem, fmt: ExportFormat, path: Path, text: str) -> None:
        if not engine.aligner_cached():
            answer = QMessageBox.question(
                self,
                "需要下载对齐模型",
                "导出字幕需要词级时间戳。\n\n"
                "首次使用会从 Hugging Face 下载时间戳对齐模型"
                "（约 1.2 GB），下载完成后即可离线使用。\n\n现在开始下载吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self._pending_align = (item, fmt, path, text)
            self._begin_download([engine.ALIGNER_MODEL], "align")
            return
        self._start_align(item, fmt, path, text)

    def _start_align(self, item: AudioItem, fmt: ExportFormat, path: Path, text: str) -> None:
        token = uuid.uuid4().hex
        self._pending_exports[token] = (fmt, path, item.uid, text)
        self._align_busy = True
        self._set_controls_enabled(False)
        self._progress.setRange(0, 0)
        self._progress.setVisible(True)
        self._hint("正在生成词级时间戳…", "accent")
        language = getattr(item.result, "language", None) if item.result else None
        self._worker.submit_align(
            token, item.path, text, language, self._options().dtype
        )

    # -------------------------------------------------------------- export
    def _export(self, fmt_key: str) -> None:
        if self._busy or self._align_busy or self._downloading:
            return
        item = self._current_item()
        if item is None:
            self._hint("请先选择要导出的文件", "error")
            return
        text = self.editor.toPlainText().strip()
        if not text:
            self._hint("没有可导出的文本", "error")
            return
        fmt = export.FORMAT_BY_KEY[fmt_key]
        default_path = item.path.with_name(item.stem + fmt.suffix)
        chosen, _ = QFileDialog.getSaveFileName(
            self, f"导出 {fmt.label}", str(default_path), fmt.filter
        )
        if not chosen:
            return
        path = Path(chosen)
        if path.suffix.lower() != fmt.suffix:
            path = path.with_suffix(fmt.suffix)
        if fmt.needs_segments and not item.segments:
            self._generate_timestamps(item, fmt, path, text)
            return
        self._write_export(fmt, path, text, item)

    def _write_export(
        self, fmt: ExportFormat, path: Path, text: str, item: Optional[AudioItem]
    ) -> None:
        language = getattr(item.result, "language", None) if item and item.result else None
        segments = item.segments if item else None
        try:
            export.write_export(
                fmt.key, path, text=text, language=language, segments=segments
            )
        except export.ExportError as exc:
            self._hint(str(exc), "error")
            return
        except Exception as exc:  # noqa: BLE001
            self._hint(f"导出失败：{exc}", "error")
            return
        self._hint(f"已导出 {fmt.label}：{path.name}", "success")
        self._hint_label.setToolTip(str(path))

    def _copy_text(self) -> None:
        text = self.editor.toPlainText()
        if not text:
            return
        QGuiApplication.clipboard().setText(text)
        self._hint(f"已复制 {len(text)} 个字符到剪贴板", "success")

    # ---------------------------------------------------------- window i/o
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if _url_paths(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = _url_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self._add_paths(paths)

    def _restore_settings(self) -> None:
        geometry = self._settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        last_dir = self._settings.value("last_dir")
        if last_dir:
            self._last_dir = Path(str(last_dir))
        for combo, key in (
            (self.model_combo, "model"),
            (self.lang_combo, "language"),
            (self.dtype_combo, "dtype"),
            (self.maxtok_combo, "max_tokens"),
        ):
            value = self._settings.value(key)
            if value is None or value == "":
                continue
            if key == "max_tokens":
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    continue
            index = combo.findData(value)
            if index >= 0:
                combo.setCurrentIndex(index)
        context = self._settings.value("context")
        if context:
            self.context_edit.setText(str(context))
        timestamps = self._settings.value("timestamps")
        if timestamps is not None:
            self.timestamp_switch.setChecked(str(timestamps).lower() in ("true", "1"))

    def _save_settings(self) -> None:
        self._settings.setValue("geometry", self.saveGeometry())
        self._settings.setValue("last_dir", str(self._last_dir))
        self._settings.setValue("model", self.model_combo.currentData())
        self._settings.setValue("language", self.lang_combo.currentData())
        self._settings.setValue("dtype", self.dtype_combo.currentData())
        self._settings.setValue("max_tokens", self.maxtok_combo.currentData() or "")
        self._settings.setValue("context", self.context_edit.text())
        self._settings.setValue("timestamps", self.timestamp_switch.isChecked())

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._save_settings()
        self._worker.cancel()
        self._worker.shutdown()
        self._worker.wait(3000)
        super().closeEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._hint(self._hint_label.toolTip() or "就绪")


def _format_bytes(value: int) -> str:
    size = float(max(value, 0))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} GB"


def _format_eta(seconds: float) -> str:
    remaining = max(int(seconds), 0)
    if remaining >= 3600:
        return f"{remaining // 3600} 小时 {remaining % 3600 // 60} 分"
    if remaining >= 60:
        return f"{remaining // 60} 分 {remaining % 60} 秒"
    return f"{max(remaining, 1)} 秒"
