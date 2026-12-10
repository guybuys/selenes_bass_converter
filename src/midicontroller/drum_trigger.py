import math

from midicontroller.tracker import MidiEvent

# One hop is about 5 ms. The lamp stays up long enough to see a short hit.
HOLD_HOPS = 16
# Ignore another hit until the drum has fallen and this mask has passed.
MASK_HOPS = 10


def peak_db(peak: float) -> float:
    if peak <= 1e-8:
        return -120.0
    return 20.0 * math.log10(peak)


class DrumTrigger:
    """A peak above the threshold is one hit. Forwarding is decided by the part."""

    def __init__(self) -> None:
        self._hot = False
        self._sent = False
        self._hold = 0
        self._mask = 0
        self._note: int | None = None

    @property
    def note(self) -> int | None:
        return self._note

    def lamp(self) -> str:
        """off, held (triggered, not sent), or sent."""
        if self._hot or self._hold > 0:
            return "sent" if self._sent else "held"
        return "off"

    def reset(self) -> list[MidiEvent]:
        events = []
        if self._note is not None:
            events.append(MidiEvent("note_off", note=self._note))
        self._note = None
        self._hot = False
        self._sent = False
        self._hold = 0
        self._mask = 0
        return events

    def feed(
        self,
        peak: float,
        threshold_db: float,
        forward: bool,
        note: int,
        velocity: int,
    ) -> list[MidiEvent]:
        hot = peak_db(peak) >= threshold_db
        events: list[MidiEvent] = []
        if self._mask > 0:
            self._mask -= 1
        if self._hold > 0:
            self._hold -= 1
            if self._hold == 0 and self._note is not None:
                events.append(MidiEvent("note_off", note=self._note))
                self._note = None
        if hot and not self._hot and self._mask == 0 and self._hold == 0:
            self._hold = HOLD_HOPS
            self._mask = MASK_HOPS
            self._sent = forward
            if forward:
                self._note = note
                events.append(MidiEvent("note_on", note=note, velocity=velocity))
        self._hot = hot
        if not self._hot and self._hold == 0:
            self._sent = False
        return events
