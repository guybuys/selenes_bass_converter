import threading
from collections import deque
from dataclasses import dataclass

# MIDI timing clock: 24 messages per quarter note.
TICKS_PER_BEAT = 24
BEATS_PER_BAR = 4
# One tick slower than this is a pause, not a tempo.
MAX_TICK_GAP_S = 0.25


@dataclass(frozen=True)
class ClockView:
    running: bool = False
    bpm: float | None = None
    beat: int = 1
    fresh: bool = False
    error: str | None = None


class MidiClock:
    """Tempo and beat from MIDI timing clock, start, continue, stop, and song position."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running = False
        self._ticks = 0
        self._bpm: float | None = None
        self._last: float | None = None
        self._deltas: deque[float] = deque(maxlen=TICKS_PER_BEAT)

    def receive(self, kind: str, when: float, pos: int | None = None) -> tuple[int, int] | None:
        """Return (previous tick, current tick) when the position moved."""
        with self._lock:
            previous = self._ticks
            if kind == "start":
                self._running = True
                self._ticks = 0
                self._forget_gap()
                return (-1, 0)
            if kind == "continue":
                self._running = True
                self._forget_gap()
            elif kind == "stop":
                self._running = False
                self._forget_gap()
            elif kind == "songpos" and pos is not None:
                self._ticks = max(0, int(pos)) * 6
                return (previous, self._ticks)
            elif kind == "clock":
                self._running = True
                self._ticks += 1
                self._measure(when)
                return (previous, self._ticks)
            return None

    def position(self) -> tuple[int, bool]:
        """Absolute tick and whether playback is running."""
        with self._lock:
            return self._ticks, self._running

    def view(self, now: float) -> ClockView:
        with self._lock:
            fresh = self._last is not None and 0 <= now - self._last <= 0.5
            beat = (self._ticks // TICKS_PER_BEAT) % BEATS_PER_BAR + 1
            return ClockView(
                running=self._running,
                bpm=self._bpm,
                beat=beat,
                fresh=fresh,
            )

    def _forget_gap(self) -> None:
        self._last = None
        self._deltas.clear()

    def _measure(self, when: float) -> None:
        previous = self._last
        self._last = when
        if previous is None:
            return
        gap = when - previous
        if gap <= 0 or gap > MAX_TICK_GAP_S:
            self._deltas.clear()
            return
        self._deltas.append(gap)
        if len(self._deltas) < TICKS_PER_BEAT:
            return
        elapsed = sum(self._deltas)
        if elapsed > 0:
            self._bpm = 60.0 * (len(self._deltas) / TICKS_PER_BEAT) / elapsed


def describe(view: ClockView) -> str:
    if view.error:
        return view.error
    tempo = None if view.bpm is None else f"{round(view.bpm)} BPM"
    if view.running and view.fresh:
        if tempo:
            return f"Clock {tempo} · beat {view.beat}"
        return f"Clock running · beat {view.beat}"
    if view.running:
        return "Clock waiting" if tempo is None else f"Clock waiting · {tempo}"
    if tempo is None:
        return "Clock —"
    return f"Clock stopped · {tempo}"
