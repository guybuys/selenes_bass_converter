from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from midicontroller.ui import look

from midicontroller.debug_log import DebugHop
from midicontroller.notes import note_name, quantize_midi

FLOOR_DB = -80.0
PITCH_LOW = 28.0
PITCH_HIGH = 67.0


class TakePlot(QWidget):
    """Level, brightness and pitch of a recording. Scroll to zoom, drag to move."""

    def __init__(self) -> None:
        super().__init__()
        self._hops: list[DebugHop] = []
        self._high: list[float] | None = None
        self._start = 0
        self._end = 0
        self._drag_x: float | None = None
        self._drag_view: tuple[int, int] | None = None
        self.setMinimumHeight(220)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def set_hops(self, hops: list[DebugHop], high_db: list[float] | None = None) -> None:
        self._hops = hops
        if high_db is not None and len(high_db) == len(hops):
            self._high = list(high_db)
        else:
            self._high = None
        self._start = 0
        self._end = len(hops)
        self.update()

    def zoom_at(self, fraction: float, factor: float) -> None:
        if len(self._hops) < 2:
            return
        span = max(1, self._end - self._start)
        new_span = int(span * factor)
        new_span = max(40, min(len(self._hops), new_span))
        center = self._start + fraction * span
        self._place(int(center - fraction * new_span), new_span)

    def _place(self, start: int, span: int) -> None:
        count = len(self._hops)
        span = max(40, min(count, span))
        start = max(0, min(start, count - span))
        self._start = start
        self._end = start + span
        self.update()

    def wheelEvent(self, event) -> None:
        if len(self._hops) < 2:
            return
        steps = event.angleDelta().y() / 120.0
        if steps == 0:
            return
        fraction = event.position().x() / max(1.0, float(self.width()))
        self.zoom_at(fraction, 0.8**steps)
        event.accept()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._hops:
            self._drag_x = event.position().x()
            self._drag_view = (self._start, self._end)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_x is None or self._drag_view is None:
            return
        span = self._drag_view[1] - self._drag_view[0]
        shift = -int((event.position().x() - self._drag_x) / max(1.0, float(self.width())) * span)
        self._place(self._drag_view[0] + shift, span)

    def mouseReleaseEvent(self, event) -> None:
        del event
        self._drag_x = None
        self._drag_view = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, event) -> None:
        del event
        self._start = 0
        self._end = len(self._hops)
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        rect = self.rect()
        painter.fillRect(rect, QColor(look.PANEL) if look.retro() else QColor("#1c1c1c"))
        hops = self._hops
        if len(hops) < 2 or self._end - self._start < 2:
            painter.setPen(QColor(look.FG) if look.retro() else QColor("#f5f5f5"))
            painter.setFont(QFont("Menlo", 12))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No recording")
            return

        width = max(1, rect.width())
        height = rect.height()
        top = 16
        bottom = height - 20
        start, end = self._start, self._end
        visible = end - start

        def y_of(db: float) -> int:
            clipped = min(0.0, max(FLOOR_DB, db))
            span = (clipped - FLOOR_DB) / abs(FLOOR_DB)
            return bottom - int(span * (bottom - top))

        def x_of(index: int) -> int:
            return int((index - start) / visible * (width - 1))

        def draw_band(values: list[float], color: QColor) -> None:
            painter.setPen(color)
            for pixel in range(width):
                first = start + pixel * visible // width
                last = start + max(1, (pixel + 1) * visible // width)
                last = min(end, max(first + 1, last))
                chunk = values[first:last]
                if not chunk:
                    continue
                painter.drawLine(pixel, y_of(min(chunk)), pixel, y_of(max(chunk)))

        levels = [hop.rms_db for hop in hops]
        draw_band(levels, QColor(look.FG) if look.retro() else QColor("#2e7d32"))
        if self._high is not None:
            draw_band(self._high, QColor(look.DIM) if look.retro() else QColor("#4fc3f7"))

        painter.setPen(QColor(look.WARN) if look.retro() else QColor("#9ecbff"))
        previous: tuple[int, int] | None = None
        for index in range(start, end):
            hop = hops[index]
            if hop.midi <= 0.0 or hop.confidence < 0.75:
                previous = None
                continue
            pitched = min(PITCH_HIGH, max(PITCH_LOW, hop.midi))
            span = (pitched - PITCH_LOW) / (PITCH_HIGH - PITCH_LOW)
            point = (x_of(index), bottom - int(span * (bottom - top)))
            if previous is not None:
                painter.drawLine(previous[0], previous[1], point[0], point[1])
            previous = point

        span_s = hops[end - 1].time_s - hops[start].time_s
        for index in range(start, end):
            hop = hops[index]
            if not hop.edge:
                continue
            x = x_of(index)
            if "onset" in hop.edge:
                painter.setPen(QColor(look.WARN) if look.retro() else QColor("#f9a825"))
                painter.drawLine(x, top, x, bottom)
                if span_s < 4.0 and hop.midi > 0.0 and hop.confidence >= 0.75:
                    painter.setFont(QFont("Menlo", 10))
                    painter.drawText(x + 3, top + 12, note_name(quantize_midi(hop.midi)))
            if "offset" in hop.edge:
                painter.setPen(QColor(look.DIM) if look.retro() else QColor("#c0392b"))
                painter.drawLine(x, bottom - 22, x, bottom)

        painter.setPen(QColor(look.DIM) if look.retro() else QColor("#9a9a9a"))
        painter.setFont(QFont("Menlo", 10))
        places = 2 if span_s < 8.0 else 0
        painter.drawText(4, height - 4, f"{hops[start].time_s:.{places}f} s")
        end_label = f"{hops[end - 1].time_s:.{places}f} s"
        painter.drawText(width - 8 - len(end_label) * 7, height - 4, end_label)
