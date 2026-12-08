from dataclasses import dataclass

from midicontroller.notes import quantize_midi
from midicontroller.settings import Settings

# Stay on the current note until the pitch is this far past the bend range.
BEND_MARGIN = 0.40
# Without pitch bend, move to the next note only after it is clearly across the boundary.
NOTE_HYSTERESIS = 0.65
# Readings this close to a candidate still count as that same note.
CANDIDATE_SLOP = 0.55


@dataclass(frozen=True)
class Frame:
    midi: float
    confidence: float
    rms_db: float


@dataclass(frozen=True)
class MidiEvent:
    kind: str
    note: int = 0
    velocity: int = 0
    pitch: int = 0
    cents: float = 0.0


class NoteTracker:
    def __init__(self) -> None:
        self.current: int | None = None
        self.bend_cents = 0.0
        self._last_bend: int | None = None
        self._quiet_run = 0
        self._pending_note: int | None = None
        self._pending_run = 0

    def reset(self) -> list[MidiEvent]:
        events: list[MidiEvent] = []
        if self.current is not None:
            events.append(MidiEvent("note_off", note=self.current))
            self.current = None
            if self._last_bend not in (None, 0):
                events.append(MidiEvent("pitchwheel", pitch=0, cents=0.0))
            self._last_bend = 0
        self._quiet_run = 0
        self._clear_pending()
        self.bend_cents = 0.0
        return events

    def center_bend(self) -> list[MidiEvent]:
        self.bend_cents = 0.0
        if self._last_bend in (None, 0):
            self._last_bend = 0
            return []
        self._last_bend = 0
        return [MidiEvent("pitchwheel", pitch=0, cents=0.0)]

    def feed(self, frame: Frame, settings: Settings) -> list[MidiEvent]:
        if not self._audible(frame, settings):
            return self._hold_or_release(settings)

        self._quiet_run = 0
        sounded = min(127.0, max(0.0, frame.midi + 12 * settings.octave))

        if self.current is None:
            return self._start_if_stable(sounded, settings)

        offset = sounded - self.current
        limit = settings.bend_semitones + BEND_MARGIN if settings.pitch_bend else NOTE_HYSTERESIS
        if abs(offset) <= limit:
            self._clear_pending()
            return self._bend(sounded, settings)

        nxt = self._remember(sounded)
        if self._pending_run < settings.attack_hops:
            return []
        previous = self.current
        self.current = nxt
        self._clear_pending()
        bend = self._bend(sounded, settings)
        return [
            MidiEvent("note_off", note=previous),
            *bend,
            MidiEvent("note_on", note=self.current, velocity=settings.velocity),
        ]

    def _audible(self, frame: Frame, settings: Settings) -> bool:
        return (
            frame.midi > 0.0
            and frame.confidence >= settings.confidence
            and frame.rms_db >= settings.silence_db
            and frame.midi >= settings.lowest_note - 0.5
        )

    def _start_if_stable(self, sounded: float, settings: Settings) -> list[MidiEvent]:
        note = self._remember(sounded)
        if self._pending_run < settings.attack_hops:
            return []
        self.current = note
        self._clear_pending()
        bend = self._bend(sounded, settings)
        return bend + [MidiEvent("note_on", note=self.current, velocity=settings.velocity)]

    def _remember(self, sounded: float) -> int:
        if self._pending_note is not None and abs(sounded - self._pending_note) <= CANDIDATE_SLOP:
            self._pending_run += 1
            return self._pending_note
        note = quantize_midi(sounded)
        self._pending_note = note
        self._pending_run = 1
        return note

    def _clear_pending(self) -> None:
        self._pending_note = None
        self._pending_run = 0

    def _hold_or_release(self, settings: Settings) -> list[MidiEvent]:
        self._clear_pending()
        if self.current is None:
            self._quiet_run = 0
            return []
        self._quiet_run += 1
        if self._quiet_run >= settings.release_hops:
            return self.reset()
        return []

    def _bend(self, sounded: float, settings: Settings) -> list[MidiEvent]:
        if not settings.pitch_bend:
            self.bend_cents = 0.0
            return []
        limit = float(settings.bend_semitones)
        offset = sounded - (self.current or 0)
        clamped = min(limit, max(-limit, offset))
        self.bend_cents = clamped * 100.0
        value = int(round(clamped / limit * 8191)) if limit else 0
        value = min(8191, max(-8192, value))
        if value == self._last_bend:
            return []
        self._last_bend = value
        return [MidiEvent("pitchwheel", pitch=value, cents=self.bend_cents)]
