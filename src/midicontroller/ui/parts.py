from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

_PAD = 40
_GAP = 6


class PartPedals(QWidget):
    """Three footswitches. The part in use is pressed and lit."""

    chosen = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self._part = 1
        self.setFixedSize(_PAD * 3 + _GAP * 2, 42)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(
            "The part now in use. A song presses its start part. "
            "Click a block, or use the pedal, to change it."
        )

    @property
    def part(self) -> int:
        return self._part

    def set_part(self, part: int) -> None:
        part = part if part in (1, 2, 3) else 1
        if part == self._part:
            return
        self._part = part
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            index = int(event.position().x() // (_PAD + _GAP))
            if index in (0, 1, 2):
                self.chosen.emit(index + 1)
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont("Menlo", 15)
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        for index in range(3):
            lit = index + 1 == self._part
            x = index * (_PAD + _GAP)
            # A pressed pedal sits a little lower than the ones at rest.
            y = 6.0 if lit else 1.0
            height = 34.0 if lit else 36.0
            box = QRectF(x, y, _PAD, height)
            painter.setPen(QColor("#1e7a4a") if lit else QColor("#3d444d"))
            painter.setBrush(QColor("#1e7a4a") if lit else QColor("#24282d"))
            painter.drawRoundedRect(box, 8, 8)
            if not lit:
                lip = QRectF(x + 4, y + 4, _PAD - 8, 5)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#3a4149"))
                painter.drawRoundedRect(lip, 2, 2)
            painter.setPen(QColor("#ffffff") if lit else QColor("#d0d4d8"))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, str(index + 1))
        painter.end()
