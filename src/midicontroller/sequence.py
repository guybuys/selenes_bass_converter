from midicontroller.clock import BEATS_PER_BAR, TICKS_PER_BEAT
from midicontroller.notes import parse_sequence
from midicontroller.tracker import MidiEvent

# A fret noise is shorter than this. The first note, and a note that stops
# the line, have to stay put for this long. One hop is about 5 ms.
START_HOLD_HOPS = 12
# A bar is four beats. Half a bar of silence ends the line, so a skipped
# last step does not play the first note of the next round.
BAR_TICKS = TICKS_PER_BEAT * BEATS_PER_BAR
REST_TICKS = BAR_TICKS // 2


class Sequencer:
    """Play a written line on the quantize grid once the bass starts it.

    The line starts when the first note has been steady. From there every
    grid plays the next written note. At a grid the bass may still be on the
    previous note or already on the current one, including an octave away.
    A short wrong reading does not count. A note that stays on a different
    pitch stops the line, and so does half a bar of silence. Both leave it
    waiting for the first step again.
    """

    def __init__(self) -> None:
        self._pattern: tuple[int, ...] = ()
        self._index = 0
        self._confirmed = False
        self._running = False
        self._candidate: int | None = None
        self._run = 0
        self._stable_note: int | None = None
        self._sounding: int | None = None
        self._last_sound_tick: int | None = None
        self._handed: int | None = None
        self._pending_live: int | None = None

    @property
    def pattern(self) -> tuple[int, ...]:
        return self._pattern

    @property
    def running(self) -> bool:
        return self._running

    @property
    def armed(self) -> bool:
        return self._confirmed and not self._running

    @property
    def sounding(self) -> int | None:
        return self._sounding

    @property
    def lit_index(self) -> int | None:
        """The step that is about to start, or the one sounding now."""
        if not self._pattern or not (self._running or self._confirmed):
            return None
        if not self._running:
            return self._index
        return (self._index - 1) % len(self._pattern)

    def status(self) -> str:
        if not self._pattern:
            return ""
        if self._running:
            return "Sequence playing"
        if self._confirmed:
            return "Sequence armed"
        return "Sequence waiting"

    def use(self, pattern: tuple[int, ...]) -> list[MidiEvent]:
        if pattern == self._pattern:
            return []
        events = self.reset()
        self._pattern = pattern
        return events

    def reset(self) -> list[MidiEvent]:
        events = []
        if self._sounding is not None:
            events.append(MidiEvent("note_off", note=self._sounding))
            self._sounding = None
        self._confirmed = False
        self._running = False
        self._candidate = None
        self._run = 0
        self._stable_note = None
        self._index = 0
        self._last_sound_tick = None
        self._handed = None
        self._pending_live = None
        return events

    def hear(self, note: int) -> bool:
        """True when the sequence keeps this pluck instead of sending it live.

        The attack is often a semitone or an octave off. The stable pitch,
        a few hops later, decides whether the line wants the note.
        """
        del note
        return bool(self._pattern)

    def hold(
        self, note: int | None, tick: int | None = None, grid: int = 0
    ) -> tuple[list[MidiEvent], int | None]:
        """The pitch on this hop, or None when the gate is closed.

        The second value is a pitch that should now go out as a normal note.
        """
        if not self._pattern:
            return [], None
        self._observe(note)
        if note is not None and tick is not None:
            self._last_sound_tick = tick
        elif self._rested(tick) and (self._running or self._confirmed):
            return self.reset(), None
        if not self._running:
            return self._while_waiting(tick, grid)
        return [], None

    def step(self, velocity: int, grid: int = 0, tick: int | None = None) -> list[MidiEvent]:
        """The quantize grid arrived. Keep counting, or stay quiet until the start."""
        del grid
        if not self._pattern:
            return []
        if self._running and self._rested(tick):
            return self.reset()
        if not self._running:
            if not self._confirmed:
                return []
            due = self._pattern[self._index]
            heard = self._stable_note
            if heard is not None and not self._pitch_is(heard, self._pattern[0]) and not self._pitch_is(heard, due):
                self._confirmed = False
                self._index = 0
                return []
            return self._emit(due, velocity)
        if self._stable_note is not None and not self._accepts(self._stable_note):
            live = self._stable_note
            events = self.reset()
            self._handed = live
            self._pending_live = live
            return events
        return self._emit(self._pattern[self._index], velocity)

    def take_live(self) -> int | None:
        """A pitch that stopped the line and should now go out as a normal note."""
        live = self._pending_live
        self._pending_live = None
        return live

    def _while_waiting(self, tick: int | None, grid: int) -> tuple[list[MidiEvent], int | None]:
        stable = self._stable_note
        if stable is not None and self._pitch_is(stable, self._pattern[0]):
            if not self._confirmed:
                self._confirmed = True
                # Just after a beat, the first step is already gone. Stay quiet
                # through it and play the second note on the next line.
                self._index = 1 if self._missed_downbeat(tick, grid) and len(self._pattern) > 1 else 0
            return [], None
        if stable is not None:
            self._confirmed = False
            self._index = 0
            if not self._pitch_is(stable, self._handed):
                self._handed = stable
                return [], stable
        return [], None

    def _missed_downbeat(self, tick: int | None, grid: int) -> bool:
        """True when the first note settled after the beat, before the next one."""
        if tick is None or grid <= 1:
            return False
        into = tick % grid
        return 0 < into < grid // 2

    def _observe(self, note: int | None) -> None:
        if note is None:
            self._candidate = None
            self._run = 0
            self._stable_note = None
            return
        if self._candidate is not None and note % 12 == self._candidate % 12:
            self._run += 1
        else:
            self._candidate = note
            self._run = 1
            # A slide or a new attack is not yet a note. Forget the one that ended.
            self._stable_note = None
        if self._run >= START_HOLD_HOPS:
            self._stable_note = self._candidate

    def _rested(self, tick: int | None) -> bool:
        if tick is None or self._last_sound_tick is None:
            return False
        return tick - self._last_sound_tick >= REST_TICKS

    def _accepts(self, note: int) -> bool:
        current = self._pattern[self._index]
        previous = self._pattern[(self._index - 1) % len(self._pattern)]
        return self._pitch_is(note, current) or self._pitch_is(note, previous)

    def _pitch_is(self, heard: int | None, written: int | None) -> bool:
        return heard is not None and written is not None and heard % 12 == written % 12

    def _emit(self, note: int, velocity: int) -> list[MidiEvent]:
        events = []
        if self._sounding is not None:
            events.append(MidiEvent("note_off", note=self._sounding))
        events.append(MidiEvent("note_on", note=note, velocity=velocity))
        self._sounding = note
        self._running = True
        self._confirmed = False
        self._index = (self._index + 1) % len(self._pattern)
        return events


def pattern_of(text: str) -> tuple[int, ...]:
    return parse_sequence(text)
