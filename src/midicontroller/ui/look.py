"""Plain window, or the green phosphor look of a retro terminal."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle

# Same phosphor as the Art-Net desk.
BG = "#031003"
PANEL = "#062406"
FG = "#39ff6a"
DIM = "#1f9a44"
WARN = "#d6ff4a"
LIT = "#0c3a14"

# Extra width of the styled bar, parked in the gap beside the settings column.
SCROLL_SHIFT = 10

_retro = False
_plain_font: QFont | None = None
_plain_style = "macos"


class PhosphorStyle(QProxyStyle):
    """Draw checkbox marks in phosphor. The active macOS accent is otherwise blue."""

    def drawPrimitive(self, element, option, painter, widget=None) -> None:
        if element != QStyle.PrimitiveElement.PE_IndicatorCheckBox:
            super().drawPrimitive(element, option, painter, widget)
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = option.rect.adjusted(1, 1, -2, -2)
        checked = bool(option.state & QStyle.StateFlag.State_On)
        painter.setPen(QPen(QColor(FG), 1))
        painter.setBrush(QColor(FG) if checked else QColor(BG))
        painter.drawRoundedRect(rect, 2, 2)
        if checked:
            painter.setPen(QPen(QColor(BG), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(rect.left() + 3, rect.center().y(), rect.center().x() - 1, rect.bottom() - 3)
            painter.drawLine(rect.center().x() - 1, rect.bottom() - 3, rect.right() - 2, rect.top() + 3)
        painter.restore()

RETRO_QSS = f"""
QMainWindow, QDialog, QMessageBox, QInputDialog {{
    background-color: {BG};
    color: {FG};
}}
QWidget {{
    color: {FG};
    font-family: "Menlo", "Monaco", "Courier New";
}}
QGroupBox {{
    background-color: {BG};
    border: 1px solid {DIM};
    margin-top: 10px;
    padding-top: 8px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
    color: {FG};
}}
QScrollArea, QScrollArea > QWidget > QWidget {{
    background-color: {BG};
}}
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: {PANEL};
    color: {FG};
    border: 1px solid {DIM};
    selection-background-color: {DIM};
    selection-color: {BG};
}}
QComboBox QAbstractItemView {{
    background-color: {PANEL};
    color: {FG};
    selection-background-color: {DIM};
    selection-color: {BG};
}}
QPushButton {{
    background-color: {PANEL};
    color: {FG};
    border: 1px solid {DIM};
    padding: 4px 8px;
}}
QPushButton:hover, QPushButton:pressed, QPushButton:checked {{
    background-color: {LIT};
    color: #b6ffc8;
}}
QCheckBox, QLabel {{
    color: {FG};
    background: transparent;
}}
QSlider::groove:horizontal {{
    background: {PANEL};
    height: 6px;
    border: 1px solid {DIM};
}}
QSlider::handle:horizontal {{
    background: {FG};
    width: 12px;
    margin: -4px 0;
}}
QScrollBar:vertical, QScrollBar:horizontal {{
    background: {BG};
}}
QScrollBar::handle {{
    background: {DIM};
}}
QToolTip {{
    background-color: {PANEL};
    color: {FG};
    border: 1px solid {DIM};
}}
QStatusBar {{
    background: {BG};
    color: {DIM};
}}
"""


def retro() -> bool:
    return _retro


def apply_look(enabled: bool) -> None:
    """Switch the running app. Painted widgets read retro() on the next paint."""
    global _retro, _plain_font, _plain_style
    _retro = bool(enabled)
    app = QApplication.instance()
    if app is None:
        return
    if _plain_font is None:
        _plain_font = QFont(app.font())
        name = app.style().objectName()
        if name and not isinstance(app.style(), PhosphorStyle):
            _plain_style = name
    if _retro:
        if not isinstance(app.style(), PhosphorStyle):
            app.setStyle(PhosphorStyle(_plain_style))
        app.setStyleSheet(RETRO_QSS)
        app.setFont(_terminal_font(app))
    else:
        app.setStyle(_plain_style)
        app.setStyleSheet("")
        app.setFont(_plain_font)


def _terminal_font(app: QApplication) -> QFont:
    del app
    font = QFont("Menlo", 12)
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font
