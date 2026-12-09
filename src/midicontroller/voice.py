from midicontroller.notes import quantize_midi
from midicontroller.settings import Settings
from midicontroller.tracker import MidiEvent

DRUM_CHANNEL = 10
KICK_NOTE = 36
END_NOTES = {"snare": 38, "hat": 42}
DRUM_HOLD_HOPS = 4
# A longer gap is a new phrase, so the octave pattern starts again.
REPEAT_GAP_MS = 280.0


class RepeatOctave:
    """On a fast repeat of one note, alternate an octave up.

    Chorus starts on the second note. Pre-chorus waits until the third,
    so a pair of the same note stays as played.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._note: int | None = None
        self._hop: int | None = None
        self._count = 0
        self._up = False

    def shift(self, note: int, hop: int, hop_ms: float, first_up: int = 2) -> int:
        gap_ms = None if self._hop is None else (hop - self._hop) * hop_ms
        if self._note == note and gap_ms is not None and 0 <= gap_ms <= REPEAT_GAP_MS:
            self._count += 1
        else:
            self._count = 1
            self._up = False
        self._note = note
        self._hop = hop
        start = 2 if first_up <= 2 else 3
        if self._count < start:
            return 0
        self._up = not self._up
        return 12 if self._up else 0


class PitchVoice:
    """One pitched note while the gate is open. A new onset replaces it."""

    def __init__(self) -> None:
        self.note: int | None = None
        self.bend_cents = 0.0
        self._last_bend: int | None = None
        self._retrigger = False
        self._wait = 0
        self._repeats = RepeatOctave()
        self._hop = 0
        self._onset_hop: int | None = None
        self._repeat_shift = 0

    def update(
        self,
        gate_open: bool,
        midi: float,
        confidence: float,
        settings: Settings,
        new_onset: bool = False,
        settle_hops: int = 0,
    ) -> list[MidiEvent]:
        self._hop += 1
        if not gate_open:
            # A short eighth still belongs to the run. A late or different note
            # starts over inside RepeatOctave.
            self._onset_hop = None
            return self.reset()
        if new_onset and self.note is not None:
            self._onset_hop = self._hop
            events = self.reset()
            self._retrigger = True
            self._wait = max(0, settle_hops)
            return events
        if self._retrigger:
            if self._wait > 0:
                self._wait -= 1
                if self._wait > 0:
                    return []
            started = self._start(midi, confidence, settings)
            if self.note is not None:
                self._retrigger = False
            return started
        if self.note is None:
            return self._start(midi, confidence, settings)
        if not settings.pitch_bend:
            return []
        return self._bend(midi, confidence, settings)

    def drop_repeats(self) -> None:
        self._repeats.reset()
        self._onset_hop = None

    def reset(self) -> list[MidiEvent]:
        self._retrigger = False
        self._wait = 0
        if self.note is None:
            self.bend_cents = 0.0
            return []
        note = self.note
        events = [MidiEvent("note_off", note=note)]
        if self._last_bend not in (None, 0):
            events.append(MidiEvent("pitchwheel", pitch=0, cents=0.0))
        self.note = None
        self._last_bend = 0
        self.bend_cents = 0.0
        return events

    def _start(self, midi: float, confidence: float, settings: Settings) -> list[MidiEvent]:
        if midi <= 0.0 or confidence < settings.confidence or midi < settings.lowest_note - 0.5:
            return []
        played = quantize_midi(midi)
        hop = self._hop if self._onset_hop is None else self._onset_hop
        self._onset_hop = None
        hop_ms = settings.hop_size / settings.sample_rate * 1000.0
        self._repeat_shift = (
            self._repeats.shift(played, hop, hop_ms, settings.repeat_from)
            if settings.repeat_octave
            else 0
        )
        sounded = min(127.0, max(0.0, midi + 12 * settings.octave + self._repeat_shift))
        self.note = quantize_midi(sounded)
        bend = self._bend(midi, confidence, settings) if settings.pitch_bend else []
        return bend + [MidiEvent("note_on", note=self.note, velocity=settings.velocity)]

    def _bend(self, midi: float, confidence: float, settings: Settings) -> list[MidiEvent]:
        if self.note is None or midi <= 0.0 or confidence < settings.confidence:
            return []
        limit = float(settings.bend_semitones)
        sounded = min(127.0, max(0.0, midi + 12 * settings.octave + self._repeat_shift))
        clamped = min(limit, max(-limit, sounded - self.note))
        self.bend_cents = clamped * 100.0
        value = int(round(clamped / limit * 8191)) if limit else 0
        value = min(8191, max(-8192, value))
        if value == self._last_bend:
            return []
        self._last_bend = value
        return [MidiEvent("pitchwheel", pitch=value, cents=self.bend_cents)]


class DrumPulse:
    """A short percussion note so a drum module and the MIDI monitor both see an end."""

    def __init__(self) -> None:
        self.note: int | None = None
        self._left = 0

    def trigger(self, note: int, velocity: int) -> list[MidiEvent]:
        events: list[MidiEvent] = []
        if self.note is not None:
            events.append(MidiEvent("note_off", note=self.note))
        events.append(MidiEvent("note_on", note=note, velocity=velocity))
        self.note = note
        self._left = DRUM_HOLD_HOPS
        return events

    def tick(self) -> list[MidiEvent]:
        if self.note is None:
            return []
        self._left -= 1
        if self._left > 0:
            return []
        note = self.note
        self.note = None
        return [MidiEvent("note_off", note=note)]

    def reset(self) -> list[MidiEvent]:
        if self.note is None:
            return []
        note = self.note
        self.note = None
        self._left = 0
        return [MidiEvent("note_off", note=note)]
