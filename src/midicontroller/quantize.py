from dataclasses import dataclass

from midicontroller.clock import TICKS_PER_BEAT
from midicontroller.tracker import MidiEvent

# A bar is four beats. MIDI clock does not carry a time signature.
GRIDS = {
    "off": 0,
    "beat": TICKS_PER_BEAT,
    "two": TICKS_PER_BEAT * 2,
    "bar": TICKS_PER_BEAT * 4,
}


def grid_ticks(mode: str) -> int:
    return GRIDS.get(mode, 0)


def grid_crossed(previous: int, current: int, grid: int) -> bool:
    """True when the clock moved onto or past a quantize line.

    A song position can jump over the exact tick. The line still counts,
    so a note is not left waiting for the next bar.
    """
    if grid <= 0 or current < 0:
        return False
    return current // grid > previous // grid


@dataclass
class _Sounding:
    note: int
    channel: int


@dataclass
class _Waiting:
    note: int
    velocity: int
    channel: int
    released: bool = False


class Quantizer:
    """Hold a note until the next clock boundary, then send it.

    A release before that boundary still starts the note there and ends it
    on the following one, so a short pluck lasts one grid step.
    """

    def __init__(self) -> None:
        self._sounding: _Sounding | None = None
        self._waiting: _Waiting | None = None
        self._end_sounding = False

    def take(self, events: list[MidiEvent], channel: int, grid: int) -> list[tuple[MidiEvent, int]]:
        if grid <= 0:
            return self._now(events, channel)
        outgoing: list[tuple[MidiEvent, int]] = []
        for event in events:
            if event.kind == "note_on":
                self._waiting = _Waiting(event.note, event.velocity, channel)
            elif event.kind == "note_off":
                if self._waiting is not None and self._waiting.note == event.note:
                    self._waiting.released = True
                elif self._sounding is not None and self._sounding.note == event.note:
                    self._end_sounding = True
            elif event.kind == "pitchwheel" and self._sounding is not None and self._waiting is None:
                if not self._end_sounding:
                    outgoing.append((event, self._sounding.channel))
        return outgoing

    def boundary(self, ticks: int, grid: int) -> list[tuple[MidiEvent, int]]:
        if grid <= 0 or ticks < 0 or ticks % grid != 0:
            return []
        outgoing: list[tuple[MidiEvent, int]] = []
        if self._sounding is not None and (self._end_sounding or self._waiting is not None):
            outgoing.append((MidiEvent("note_off", note=self._sounding.note), self._sounding.channel))
            self._sounding = None
            self._end_sounding = False
        if self._waiting is not None:
            waiting = self._waiting
            self._waiting = None
            outgoing.append(
                (MidiEvent("note_on", note=waiting.note, velocity=waiting.velocity), waiting.channel)
            )
            self._sounding = _Sounding(waiting.note, waiting.channel)
            self._end_sounding = waiting.released
        return outgoing

    def release(self) -> list[tuple[MidiEvent, int]]:
        """Note-off anything already sent, and drop a note that was still waiting."""
        outgoing: list[tuple[MidiEvent, int]] = []
        if self._sounding is not None:
            outgoing.append((MidiEvent("note_off", note=self._sounding.note), self._sounding.channel))
        self._waiting = None
        self._sounding = None
        self._end_sounding = False
        return outgoing

    def abandon(self) -> bool:
        """Forget the queue. True when a note-on was never sent."""
        unsent_only = self._waiting is not None and self._sounding is None
        self._waiting = None
        self._sounding = None
        self._end_sounding = False
        return unsent_only

    def _now(self, events: list[MidiEvent], channel: int) -> list[tuple[MidiEvent, int]]:
        outgoing = self._flush()
        for event in events:
            if event.kind == "note_on":
                self._sounding = _Sounding(event.note, channel)
                self._end_sounding = False
            elif event.kind == "note_off" and self._sounding is not None and self._sounding.note == event.note:
                self._sounding = None
                self._end_sounding = False
            outgoing.append((event, channel))
        return outgoing

    def _flush(self) -> list[tuple[MidiEvent, int]]:
        outgoing: list[tuple[MidiEvent, int]] = []
        if self._waiting is not None:
            waiting = self._waiting
            self._waiting = None
            if self._sounding is not None:
                outgoing.append((MidiEvent("note_off", note=self._sounding.note), self._sounding.channel))
            outgoing.append((MidiEvent("note_on", note=waiting.note, velocity=waiting.velocity), waiting.channel))
            self._sounding = _Sounding(waiting.note, waiting.channel)
            self._end_sounding = waiting.released
        if self._end_sounding and self._sounding is not None:
            outgoing.append((MidiEvent("note_off", note=self._sounding.note), self._sounding.channel))
            self._sounding = None
            self._end_sounding = False
        return outgoing
