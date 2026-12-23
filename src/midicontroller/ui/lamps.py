import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from midicontroller.ui import look

_FILL = {"off": "#24282d", "held": "#c0392b", "sent": "#1e7a4a"}
_INK = {"off": "#8a8f96", "held": "#ffffff", "sent": "#ffffff"}


class TriggerLamp(QWidget):
    """Dark below the threshold, red when held back, green when the note is sent."""

    clicked = Signal()

    def __init__(self, title: str) -> None:
        super().__init__()
        self._title = title
        self._state = "off"
        self._flash_until = 0.0
        self.setMinimumHeight(48)
        self.setMinimumWidth(120)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_state(self, state: str) -> None:
        self._state = state if state in _FILL else "off"
        self.update()

    def flash(self) -> None:
        self._flash_until = time.monotonic() + 0.12
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        del event
        state = "sent" if time.monotonic() < self._flash_until else self._state
        painter = QPainter(self)
        if look.retro():
            fill = {"off": look.PANEL, "held": look.WARN, "sent": look.FG}[state]
            ink = look.BG if state != "off" else look.DIM
            painter.setPen(QColor(look.DIM) if state == "off" else QColor(fill))
            painter.setBrush(QColor(fill))
        else:
            ink = _INK[state]
            painter.setPen(QColor("#3d444d") if state == "off" else QColor(_FILL[state]))
            painter.setBrush(QColor(_FILL[state]))
        box = self.rect().adjusted(0, 0, -1, -1)
        painter.drawRoundedRect(box, 6, 6)
        painter.setPen(QColor(ink))
        painter.setFont(QFont("Menlo", 13))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self._title)
        painter.end()
