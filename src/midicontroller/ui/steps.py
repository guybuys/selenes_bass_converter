from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from midicontroller.ui import look


class SequenceSteps(QWidget):
    """One block per written step. The current step is lit."""

    def __init__(self) -> None:
        super().__init__()
        self._names: tuple[str, ...] = ()
        self._lit: int | None = None
        self.setMinimumHeight(56)

    def set_steps(self, names: tuple[str, ...] | list[str], lit: int | None) -> None:
        self._names = tuple(names)
        self._lit = lit
        self.update()

    def paintEvent(self, event) -> None:
        del event
        if not self._names:
            return
        painter = QPainter(self)
        painter.setFont(QFont("Menlo", 12))
        gap = 6
        count = len(self._names)
        width = (self.width() - gap * (count - 1)) / count
        height = max(1.0, self.height() - 8)
        for index, name in enumerate(self._names):
            box = QRectF(index * (width + gap), 4, max(1.0, width), height)
            lit = index == self._lit
            if look.retro():
                painter.setPen(QColor(look.FG) if lit else QColor(look.DIM))
                painter.setBrush(QColor(look.LIT) if lit else QColor(look.PANEL))
            else:
                painter.setPen(QColor("#1e7a4a") if lit else QColor("#3d444d"))
                painter.setBrush(QColor("#1e7a4a") if lit else QColor("#24282d"))
            painter.drawRoundedRect(box, 6, 6)
            if look.retro():
                painter.setPen(QColor(look.FG) if lit else QColor(look.DIM))
            else:
                painter.setPen(QColor("#ffffff") if lit else QColor("#c5c5c5"))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, name)
        painter.end()
