from midicontroller.notes import quantize_midi
from midicontroller.settings import Settings

# How long a new pitch must sit still before it is a note. 10 hops is about 53 ms.
HOLD_HOPS = 10
# After a loud pluck, let that attack settle before a pitch change can count.
LOCKOUT_HOPS = 16
# A move of exactly one or two octaves is often the estimate slipping onto a harmonic.
SAME_SLOP = 0.7
CANDIDATE_SLOP = 0.55
# The new note has to be clearly present, not the last rustle of a dying one.
CLEAR_MARGIN_DB = 17.0
# An octave that was actually played moves the level, or the pluck gets brighter.
LEVEL_SHIFT_DB = 3.0
BRIGHT_RISE_DB = 7.0
# Level and brightness from before the pitch moved. 12 hops is about 64 ms.
BASE_HOPS = 12


class PitchWatch:
    """Starts another note when the pitch settles on a new one while the level stays up.

    The level gate misses a note that is softer than the one still ringing.
    An octave counts only when the level moves or the pluck gets brighter.
    A harmonic slip stays at the same level and does not.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._held: int | None = None
        self._candidate: float | None = None
        self._count = 0
        self._lock = 0
        self._recent: list[tuple[float, float | None]] = []
        self._base_rms: float | None = None
        self._base_bright: float | None = None
        self._peak_bright: float | None = None

    def feed(
        self,
        gate_open: bool,
        midi: float,
        confidence: float,
        rms_db: float,
        level_onset: bool,
        settings: Settings,
        bright_db: float | None = None,
    ) -> list[str]:
        if level_onset:
            self._lock = LOCKOUT_HOPS
            self._held = None
            self._candidate = None
            self._count = 0
            self._recent = []
        if not gate_open:
            self.reset()
            return []
        clear = rms_db >= settings.silence_db + CLEAR_MARGIN_DB
        usable = (
            clear
            and midi > 0.0
            and confidence >= settings.confidence
            and midi >= settings.lowest_note - 0.5
        )
        if not usable:
            self._candidate = None
            self._count = 0
            return []
        if self._lock > 0 or self._held is None or abs(midi - self._held) < SAME_SLOP:
            if self._lock > 0:
                self._lock -= 1
            if self._held is not None and abs(midi - self._held) < SAME_SLOP:
                self._candidate = None
                self._count = 0
                self._remember(rms_db, bright_db)
                return []
            self._adopt(midi)
            return []
        if self._candidate is not None and abs(midi - self._candidate) < CANDIDATE_SLOP:
            self._count += 1
        else:
            self._begin_candidate(midi, rms_db, bright_db)
        self._follow_candidate(bright_db)
        if self._count < HOLD_HOPS:
            return []
        new = quantize_midi(self._candidate)
        self._candidate = None
        self._count = 0
        if not self._played(new, rms_db):
            return []
        self._held = new
        self._recent = []
        return ["onset"]

    def _remember(self, rms_db: float, bright_db: float | None) -> None:
        self._recent.append((rms_db, bright_db))
        if len(self._recent) > BASE_HOPS:
            del self._recent[0]

    def _begin_candidate(self, midi: float, rms_db: float, bright_db: float | None) -> None:
        self._candidate = midi
        self._count = 1
        if self._recent:
            self._base_rms = self._recent[0][0]
            self._base_bright = self._recent[0][1]
            peaks = [item[1] for item in self._recent if item[1] is not None]
            self._peak_bright = max(peaks) if peaks else bright_db
        else:
            self._base_rms = rms_db
            self._base_bright = bright_db
            self._peak_bright = bright_db
        self._follow_candidate(bright_db)

    def _follow_candidate(self, bright_db: float | None) -> None:
        if bright_db is None or self._peak_bright is None:
            if bright_db is not None:
                self._peak_bright = bright_db
            return
        if bright_db > self._peak_bright:
            self._peak_bright = bright_db

    def _played(self, new: int, rms_db: float) -> bool:
        if self._held is None or abs(new - self._held) % 12 != 0 or abs(new - self._held) < 12:
            return True
        if self._base_rms is None:
            return False
        moved = abs(rms_db - self._base_rms) >= LEVEL_SHIFT_DB
        brighter = (
            self._peak_bright is not None
            and self._base_bright is not None
            and self._peak_bright - self._base_bright >= BRIGHT_RISE_DB
        )
        return moved or brighter

    def _adopt(self, midi: float) -> None:
        if self._candidate is not None and abs(midi - self._candidate) < CANDIDATE_SLOP:
            self._count += 1
        else:
            self._candidate = midi
            self._count = 1
        if self._count < HOLD_HOPS:
            return
        self._held = quantize_midi(self._candidate)
        self._candidate = None
        self._count = 0
