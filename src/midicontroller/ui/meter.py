import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from midicontroller.ui import look

METER_FLOOR_DB = -60.0


class LevelMeter(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._db = METER_FLOOR_DB
        self._clip = False
        self.setMinimumHeight(36)
        self.setMinimumWidth(280)

    def set_level(self, db: float, clip: bool) -> None:
        self._db = db
        self._clip = clip
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        rect = self.rect().adjusted(0, 0, -1, -1)
        painter.fillRect(rect, QColor(look.PANEL) if look.retro() else QColor("#1c1c1c"))
        span = (min(0.0, self._db) - METER_FLOOR_DB) / abs(METER_FLOOR_DB)
        span = min(1.0, max(0.0, span))
        fill = rect.adjusted(0, 0, int((span - 1.0) * rect.width()), 0)
        if look.retro():
            color = QColor(look.WARN) if self._clip or self._db >= -12.0 else QColor(look.FG)
        elif self._clip or self._db >= -3.0:
            color = QColor("#c0392b")
        elif self._db >= -12.0:
            color = QColor("#f9a825")
        else:
            color = QColor("#2e7d32")
        painter.fillRect(fill, color)
        if look.retro():
            painter.setPen(QColor(look.DIM))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)
        painter.setPen(QColor(look.WARN) if look.retro() else QColor("#f5f5f5"))
        painter.setFont(QFont("Menlo", 11))
        if self._clip:
            painter.drawText(
                rect.adjusted(0, 0, -8, 0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                "CLIP",
            )
        painter.end()


class ThresholdMeter(QWidget):
    """A level bar with a mark at the trigger threshold. Not a gain control."""

    def __init__(self) -> None:
        super().__init__()
        self._db = METER_FLOOR_DB
        self._held = METER_FLOOR_DB
        self._until = 0.0
        self._threshold = -18.0
        self.setMinimumHeight(28)
        self.setMinimumWidth(140)

    def set_reading(self, db: float, threshold: float) -> None:
        now = time.monotonic()
        self._db = db
        if db >= self._held or now >= self._until:
            self._held = db
            self._until = now + 0.35
        self._threshold = threshold
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        rect = self.rect().adjusted(0, 4, -1, -5)
        painter.fillRect(rect, QColor(look.PANEL) if look.retro() else QColor("#1c1c1c"))
        span = (min(0.0, self._held) - METER_FLOOR_DB) / abs(METER_FLOOR_DB)
        span = min(1.0, max(0.0, span))
        fill = rect.adjusted(0, 0, int((span - 1.0) * rect.width()), 0)
        if look.retro():
            hot = self._held >= self._threshold
            painter.fillRect(fill, QColor(look.WARN) if hot else QColor(look.DIM))
        else:
            painter.fillRect(fill, QColor("#2e7d32") if self._held < self._threshold else QColor("#f9a825"))
        mark = (min(0.0, max(METER_FLOOR_DB, self._threshold)) - METER_FLOOR_DB) / abs(METER_FLOOR_DB)
        x = rect.left() + int(mark * rect.width())
        if look.retro():
            painter.setPen(QColor(look.DIM))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)
        painter.setPen(QColor(look.FG) if look.retro() else QColor("#f5f5f5"))
        painter.drawLine(x, rect.top() - 3, x, rect.bottom() + 3)
        painter.end()
