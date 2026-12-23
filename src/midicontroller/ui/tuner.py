from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from midicontroller.ui import look

# A bass in tune sits inside this many cents of the nearest semitone.
IN_TUNE_CENTS = 5.0
SPAN_CENTS = 50.0


class TunerBar(QWidget):
    """A needle for how sharp or flat the bass is. Nothing here is sent as MIDI."""

    def __init__(self) -> None:
        super().__init__()
        self._cents: float | None = None
        self.setMinimumHeight(36)
        self.setMinimumWidth(280)

    def set_cents(self, cents: float | None) -> None:
        self._cents = cents
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        rect = self.rect().adjusted(0, 0, -1, -1)
        painter.fillRect(rect, QColor(look.PANEL) if look.retro() else QColor("#1c1c1c"))
        center = rect.center().x()
        painter.setPen(QColor(look.DIM) if look.retro() else QColor("#666666"))
        painter.drawLine(center, rect.top() + 4, center, rect.bottom() - 4)
        if self._cents is None:
            return
        limited = min(SPAN_CENTS, max(-SPAN_CENTS, self._cents))
        x = center + int(limited / SPAN_CENTS * (rect.width() / 2 - 8))
        in_tune = abs(self._cents) <= IN_TUNE_CENTS
        painter.setPen(Qt.PenStyle.NoPen)
        if look.retro():
            painter.setBrush(QColor(look.FG) if in_tune else QColor(look.WARN))
        else:
            painter.setBrush(QColor("#2e7d32") if in_tune else QColor("#f9a825"))
        painter.drawRect(x - 2, rect.top() + 6, 4, rect.height() - 12)
        painter.setPen(QColor(look.FG) if look.retro() else QColor("#f5f5f5"))
        painter.setFont(QFont("Menlo", 11))
        label = "in tune" if in_tune else f"{self._cents:+.0f} cents"
        painter.drawText(rect.adjusted(8, 0, -8, 0), int(Qt.AlignmentFlag.AlignVCenter), label)
