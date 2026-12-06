"""Small reusable widgets that give the window its look."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListView,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .audio import AUDIO_SUFFIXES, AudioItem, format_duration
from .icons import pixmap


class Card(QFrame):
    """White rounded panel used for every section."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")


class StatusDot(QWidget):
    COLORS = {
        "pending": theme.IDLE_DOT,
        "running": theme.ACCENT,
        "done": theme.SUCCESS,
        "error": theme.DANGER,
        "cancelled": theme.WARN,
    }

    def __init__(self, status: str = "pending", size: int = 8, parent=None) -> None:
        super().__init__(parent)
        self._status = status
        self._size = size
        self.setFixedSize(size, size)

    def set_status(self, status: str) -> None:
        if status != self._status:
            self._status = status
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.COLORS.get(self._status, theme.IDLE_DOT)))
        inset = 0.5
        painter.drawEllipse(
            QRectF(inset, inset, self._size - 2 * inset, self._size - 2 * inset)
        )


class DropZone(QFrame):
    """Dashed drop target that also opens the file picker on click."""

    files_dropped = Signal(list)
    clicked = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(72)
        self._build()
        self._apply_style(False)

    def _build(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 0, 18, 0)
        layout.setSpacing(12)
        layout.addStretch(1)

        self._icon = QLabel()
        self._icon.setPixmap(pixmap("music", theme.ACCENT, 22))
        self._icon.setFixedSize(24, 24)
        layout.addWidget(self._icon)

        text_box = QVBoxLayout()
        text_box.setSpacing(2)
        self._title = QLabel("拖入音频文件，或点击选择")
        self._title.setStyleSheet(f"color:{theme.TEXT};font-size:13px;font-weight:600;")
        self._subtitle = QLabel("支持 WAV / M4A / MP3 / FLAC 等，非 WAV 自动转码")
        self._subtitle.setObjectName("Hint")
        text_box.addWidget(self._title)
        text_box.addWidget(self._subtitle)
        layout.addLayout(text_box)
        layout.addStretch(1)

    def _apply_style(self, active: bool) -> None:
        border = theme.ACCENT if active else theme.BORDER_STRONG
        background = theme.ACCENT_SOFT if active else theme.CARD_SOFT
        style = "dashed" if not active else "solid"
        self.setStyleSheet(
            f"QFrame#DropZone {{background:{background};border:1px {style} {border};"
            "border-radius:10px;}"
        )

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if _url_paths(event.mimeData()):
            event.acceptProposedAction()
            self._apply_style(True)

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._apply_style(False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._apply_style(False)
        paths = _url_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.files_dropped.emit(paths)



class _PopupItemDelegate(QStyledItemDelegate):
    """Inset, rounded highlight so popup rows never square off the card."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        option = QStyleOptionViewItem(option)
        self.initStyleOption(option, index)

        selected = bool(option.state & QStyle.State_Selected)
        hovered = bool(option.state & QStyle.State_MouseOver)
        body = QRectF(option.rect).adjusted(3.0, 1.5, -3.0, -1.5)
        if selected or hovered:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(theme.ACCENT) if selected else QColor(theme.ACCENT_SOFT))
            painter.drawRoundedRect(body, 6, 6)
            painter.restore()

        # Let the base delegate render the text only; the fill above replaces
        # the stock rectangular highlight.
        option.state &= ~(
            QStyle.State_Selected | QStyle.State_MouseOver | QStyle.State_HasFocus
        )
        option.rect = option.rect.adjusted(8, 0, -8, 0)
        if selected:
            option.palette.setColor(QPalette.ColorRole.Text, QColor("#FFFFFF"))
        super().paint(painter, option, index)

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        size = super().sizeHint(option, index)
        return QSize(size.width() + 24, max(size.height(), 22) + 10)


class _ComboPopupView(QListView):
    """Popup list that paints its own rounded card instead of a square frame."""

    RADIUS = 10

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet("QListView { background: transparent; border: none; padding: 5px; }")
        self.viewport().setAutoFillBackground(False)
        self.setItemDelegate(_PopupItemDelegate(self))
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def paintEvent(self, event) -> None:
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(
            QRectF(self.viewport().rect()).adjusted(0.5, 0.5, -0.5, -0.5),
            self.RADIUS,
            self.RADIUS,
        )
        painter.setPen(QPen(QColor(theme.BORDER), 1))
        painter.setBrush(QColor(theme.CARD))
        painter.drawPath(path)
        painter.end()
        super().paintEvent(event)


def make_rounded_popup(widget: QWidget) -> None:
    """Let a popup window (menu, combo drop-down) paint its own rounded card.

    The window background is removed so the corners outside the rounded panel
    stay transparent instead of showing a square system frame.
    """

    widget.setAutoFillBackground(False)
    widget.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    widget.setWindowFlags(
        widget.windowFlags()
        | Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.NoDropShadowWindowHint
    )


class RoundedComboBox(QComboBox):
    """Combo box whose drop-down is a translucent, rounded card."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        view = _ComboPopupView()
        self.setView(view)
        popup = view.parentWidget()
        if popup is not None:
            make_rounded_popup(popup)
            popup.setStyleSheet("QFrame { background: transparent; border: none; }")


def _url_paths(mime) -> list[Path]:
    if not mime.hasUrls():
        return []
    paths = []
    for url in mime.urls():
        if not url.isLocalFile():
            continue
        path = Path(url.toLocalFile())
        if path.is_file() and path.suffix.lower() in AUDIO_SUFFIXES:
            paths.append(path)
    return paths


class FileRow(QFrame):
    """One audio file in the list: status dot, name, duration, remove button."""

    clicked = Signal(object)
    removed = Signal(object)

    STATUS_TEXT = {
        "pending": "待转写",
        "running": "转写中…",
        "done": "已完成",
        "error": "失败",
        "cancelled": "已取消",
    }

    def __init__(self, item: AudioItem, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.item = item
        self._selected = False
        self.setObjectName("FileRow")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(50)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._metrics = QFontMetrics(self.font())
        self._build()
        self._refresh()

    def _build(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 6, 6)
        layout.setSpacing(10)

        self.dot = StatusDot("pending")
        dot_box = QVBoxLayout()
        dot_box.addStretch(1)
        dot_box.addWidget(self.dot)
        dot_box.addStretch(1)
        layout.addLayout(dot_box)

        text_box = QVBoxLayout()
        text_box.setSpacing(1)
        self.name_label = QLabel()
        self.name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.name_label.setStyleSheet(f"color:{theme.TEXT};font-size:13px;font-weight:500;")
        self.meta_label = QLabel()
        self.meta_label.setObjectName("HintFaint")
        text_box.addWidget(self.name_label)
        text_box.addWidget(self.meta_label)
        layout.addLayout(text_box, 1)

        self.remove_btn = QPushButton()
        self.remove_btn.setObjectName("IconButton")
        self.remove_btn.setIcon(self._icon())
        self.remove_btn.setFixedSize(26, 26)
        self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_btn.setToolTip("移除")
        self.remove_btn.clicked.connect(lambda: self.removed.emit(self))
        self.remove_btn.setVisible(False)
        layout.addWidget(self.remove_btn)

        self._apply_style()

    def _icon(self):
        from PySide6.QtGui import QIcon

        return QIcon(pixmap("close", theme.TEXT_MUTED, 14))

    def _apply_style(self) -> None:
        if self._selected:
            self.setStyleSheet(
                f"QFrame#FileRow {{background:{theme.ACCENT_SOFT};"
                f"border:1px solid {theme.ACCENT_SOFT_BORDER};border-radius:9px;}}"
            )
        else:
            self.setStyleSheet(
                "QFrame#FileRow {background:transparent;border:1px solid transparent;"
                "border-radius:9px;}"
                "QFrame#FileRow:hover {background:#F6F8FC;border-color:#EEF1F7;}"
            )

    def set_selected(self, selected: bool) -> None:
        if selected != self._selected:
            self._selected = selected
            self._apply_style()

    def set_status(self, status: str) -> None:
        self.item.status = status
        self.dot.set_status(status)
        self._refresh()

    def set_duration(self, seconds: Optional[float]) -> None:
        self.item.duration = seconds
        self._refresh()

    def _refresh(self) -> None:
        self.name_label.setToolTip(str(self.item.path))
        self.meta_label.setText(
            f"{format_duration(self.item.duration)} · "
            f"{self.STATUS_TEXT.get(self.item.status, '')}"
            + (f" · {self.item.error}" if self.item.error and self.item.status == "error" else "")
        )
        self._elide()

    def _elide(self) -> None:
        width = max(80, self.name_label.width())
        self.name_label.setText(
            self._metrics.elidedText(self.item.name, Qt.TextElideMode.ElideMiddle, width)
        )

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def enterEvent(self, event) -> None:  # noqa: N802
        if self.item.status != "running":
            self.remove_btn.setVisible(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.remove_btn.setVisible(False)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self)
        super().mouseReleaseEvent(event)


class ToggleSwitch(QAbstractButton):
    """Pill-shaped on/off switch."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(38, 22)
        self._offset = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set_offset)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(38, 22)

    def hitButton(self, pos: QPoint) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def _set_offset(self, value) -> None:
        self._offset = float(value)
        self.update()

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        super().setChecked(checked)
        if not self._anim.state() == QVariantAnimation.State.Running:
            self._offset = 1.0 if checked else 0.0
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        track = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        if self.isChecked():
            painter.setBrush(QColor(theme.ACCENT))
        else:
            painter.setBrush(QColor("#D6DCE7"))
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)

        # knob
        diameter = self.height() - 6
        x = 3 + self._offset * (self.width() - diameter - 6)
        painter.setBrush(QColor("#FFFFFF"))
        painter.setPen(QPen(QColor(0, 0, 0, 18), 1))
        painter.drawEllipse(QRectF(x, 3, diameter, diameter))


def field(label: str, widget: QWidget) -> QWidget:
    """Caption above an input, the pattern used across the params card."""
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(5)
    caption = QLabel(label)
    caption.setObjectName("FieldLabel")
    layout.addWidget(caption)
    layout.addWidget(widget)
    return box
