from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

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
        painter.fillRect(rect, QColor("#1c1c1c"))
        span = (min(0.0, self._db) - METER_FLOOR_DB) / abs(METER_FLOOR_DB)
        span = min(1.0, max(0.0, span))
        fill = rect.adjusted(0, 0, int((span - 1.0) * rect.width()), 0)
        if self._clip or self._db >= -3.0:
            color = QColor("#c0392b")
        elif self._db >= -12.0:
            color = QColor("#f9a825")
        else:
            color = QColor("#2e7d32")
        painter.fillRect(fill, color)
        painter.setPen(QColor("#f5f5f5"))
        painter.setFont(QFont("Menlo", 11))
        if self._clip:
            painter.drawText(
                rect.adjusted(0, 0, -8, 0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                "CLIP",
            )
        painter.end()
