"""Visual language for the app: palette, fonts and stylesheet.

All colours live here so the QSS and the custom-painted widgets cannot drift.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont

# --- palette ---------------------------------------------------------------
BG = "#F4F6F9"
CARD = "#FFFFFF"
CARD_SOFT = "#FAFBFD"
BORDER = "#E4E8EF"
BORDER_STRONG = "#D5DBE6"
TEXT = "#1B2130"
TEXT_MUTED = "#78839A"
TEXT_FAINT = "#A7AFBF"
ACCENT = "#2F6FED"
ACCENT_HOVER = "#2A63D6"
ACCENT_PRESSED = "#2152B8"
ACCENT_SOFT = "#EDF3FF"
ACCENT_SOFT_BORDER = "#C9DAFF"
SUCCESS = "#1FA971"
SUCCESS_SOFT = "#E9F7F1"
WARN = "#D08A1E"
WARN_SOFT = "#FDF4E3"
DANGER = "#E5484D"
DANGER_SOFT = "#FDECEC"
IDLE_DOT = "#C3CAD8"

UI_FAMILIES = ["PingFang SC", "Hiragino Sans GB", "Helvetica Neue", "Arial"]

FONT_SMALL = 11
FONT_BODY = 12
FONT_INPUT = 13
FONT_TITLE = 16
FONT_SECTION = 13


def app_font() -> QFont:
    font = QFont()
    font.setFamilies(UI_FAMILIES)
    font.setPixelSize(FONT_INPUT)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def color(value: str, alpha: int | None = None) -> QColor:
    """QColor from a palette string, optionally with 0-255 alpha."""
    c = QColor(value)
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def stylesheet(asset_dir: Path) -> str:
    """Build the global QSS. ``asset_dir`` holds generated arrow images."""
    chevron = (asset_dir / "chevron_down.svg").as_posix()
    return f"""
* {{
    outline: none;
}}
QWidget {{
    color: {TEXT};
    font-family: "PingFang SC", "Hiragino Sans GB", "Helvetica Neue", "Arial";
    font-size: {FONT_INPUT}px;
}}
QWidget#Root {{
    background: {BG};
}}
QFrame#StatusChip {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QFrame#Card {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QLabel#AppTitle {{
    font-size: {FONT_TITLE}px;
    font-weight: 600;
    color: {TEXT};
}}
QLabel#AppSubtitle {{
    font-size: {FONT_SMALL}px;
    color: {TEXT_MUTED};
}}
QLabel#SectionTitle {{
    font-size: {FONT_SECTION}px;
    font-weight: 600;
    color: {TEXT};
}}
QLabel#FieldLabel {{
    font-size: {FONT_SMALL}px;
    color: {TEXT_MUTED};
    font-weight: 500;
}}
QLabel#Hint {{
    font-size: {FONT_SMALL}px;
    color: {TEXT_MUTED};
}}
QLabel#HintFaint {{
    font-size: {FONT_SMALL}px;
    color: {TEXT_FAINT};
}}
QLabel#Chip {{
    font-size: {FONT_SMALL}px;
    color: {TEXT_MUTED};
    background: {CARD_SOFT};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 2px 8px;
}}
QPushButton {{
    background: {CARD};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 6px 14px;
    color: {TEXT};
    font-size: {FONT_INPUT}px;
    font-weight: 500;
}}
QPushButton:hover {{
    background: #F3F5F9;
}}
QPushButton:pressed {{
    background: #E9EDF4;
}}
QPushButton:disabled {{
    color: {TEXT_FAINT};
    border-color: {BORDER};
    background: {CARD_SOFT};
}}
QPushButton#Primary {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
    color: #FFFFFF;
    font-weight: 600;
    padding: 7px 20px;
}}
QPushButton#Primary:hover {{
    background: {ACCENT_HOVER};
    border-color: {ACCENT_HOVER};
}}
QPushButton#Primary:pressed {{
    background: {ACCENT_PRESSED};
    border-color: {ACCENT_PRESSED};
}}
QPushButton#Primary:disabled {{
    background: #B9CBEF;
    border-color: #B9CBEF;
    color: #F4F7FE;
}}
QPushButton#Ghost {{
    background: transparent;
    border: 1px solid transparent;
    color: {TEXT_MUTED};
    padding: 4px 10px;
}}
QPushButton#Ghost:hover {{
    background: #F0F3F8;
    color: {TEXT};
}}
QPushButton#IconButton {{
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 4px;
}}
QPushButton#IconButton:hover {{
    background: #EEF1F6;
}}
QPushButton#TableHeader {{
    background: transparent;
    border: none;
    color: {TEXT_MUTED};
    padding: 4px 6px;
    text-align: left;
}}
QToolButton {{
    background: {CARD};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 6px 12px;
    color: {TEXT};
    font-size: {FONT_INPUT}px;
    font-weight: 500;
}}
QToolButton:hover {{
    background: #F3F5F9;
}}
QToolButton:disabled {{
    color: {TEXT_FAINT};
    border-color: {BORDER};
}}
QToolButton::menu-indicator {{
    image: none;
}}
QLineEdit, QComboBox {{
    background: {CARD_SOFT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 0px 10px;
    min-height: 32px;
    selection-background-color: {ACCENT};
    selection-color: #FFFFFF;
    color: {TEXT};
}}
QLineEdit:hover, QComboBox:hover {{
    border-color: {BORDER_STRONG};
}}
QLineEdit:focus, QComboBox:focus {{
    border-color: {ACCENT};
    background: {CARD};
}}
QLineEdit:disabled, QComboBox:disabled {{
    color: {TEXT_FAINT};
    background: {BG};
}}
QComboBox::drop-down {{
    border: none;
    width: 26px;
}}
QComboBox::down-arrow {{
    image: url({chevron});
    width: 12px;
    height: 12px;
}}
QComboBox QAbstractItemView {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 4px;
    outline: 0;
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
}}
QPlainTextEdit#Transcript {{
    background: {CARD};
    border: none;
    color: {TEXT};
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
    padding: 2px 4px;
    font-size: 14px;
    line-height: 170%;
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px 0;
}}
QScrollBar::handle:vertical {{
    background: #CFD6E2;
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: #B8C1D1;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    height: 0;
}}
QProgressBar {{
    background: #E9EDF4;
    border: none;
    border-radius: 2px;
    max-height: 4px;
    min-height: 4px;
}}
QProgressBar::chunk {{
    background: {ACCENT};
    border-radius: 2px;
}}
QMenu {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{
    margin: 1px 4px;
    padding: 7px 22px 7px 12px;
    border-radius: 6px;
    color: {TEXT};
}}
QMenu::item:selected {{
    background: {ACCENT_SOFT};
}}
QMenu::item:disabled {{
    color: {TEXT_FAINT};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 5px 8px;
}}
QToolTip {{
    background: #2A3040;
    color: #FFFFFF;
    border: none;
    padding: 5px 8px;
    border-radius: 6px;
    font-size: {FONT_SMALL}px;
}}
QMessageBox {{
    background: {CARD};
}}
"""
