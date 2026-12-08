import math

import numpy as np


class LevelMeasure:
    """Level over one cycle of the lowest note.

    A low bass note is a pulse and a quiet half. A 5 ms hop lands in one of
    the two, so the level pumps and the gate starts the same note again.
    """

    def __init__(self, window: int) -> None:
        self.window = max(1, window)
        self._samples = np.zeros(self.window, dtype=np.float32)
        self._filled = 0

    def reset(self) -> None:
        self._samples[:] = 0.0
        self._filled = 0

    def push(self, block: np.ndarray) -> float:
        incoming = np.asarray(block, dtype=np.float32).reshape(-1)
        count = int(incoming.size)
        if count <= 0:
            return -120.0
        if count >= self.window:
            self._samples[:] = incoming[-self.window :]
            self._filled = self.window
        elif self._filled + count <= self.window:
            self._samples[self._filled : self._filled + count] = incoming
            self._filled += count
        else:
            keep = self.window - count
            self._samples[:keep] = self._samples[self._filled - keep : self._filled]
            self._samples[keep:] = incoming
            self._filled = self.window
        frame = self._samples[: self._filled]
        power = float(np.dot(frame, frame)) / frame.size
        return 20.0 * math.log10(math.sqrt(power) + 1e-12)


# A real note stays above the threshold. A mute click rises and dies within a few hops.
CONFIRM_HOPS = 6
ONSET_MARGIN_DB = 3.0
# After a pluck, follow the level up so the rest of that attack is not a second note.
REFRACTORY_HOPS = 4
# The reference level may rise this fast without counting as a new pluck (~66 dB/s).
LEAK_DB_PER_HOP = 0.35


class NoteGate:
    """Note start and end from level only. Pitch is not consulted.

    A line that begins and ends in silence uses the silence threshold.
    A new pluck while a note is still sounding is a rise above the recent level.
    The rise has to hold for confirm_hops, so a mute bump does not become a note.
    """

    def __init__(self, confirm_hops: int = CONFIRM_HOPS) -> None:
        self.confirm_hops = confirm_hops
        self.open = False
        self._arm = 0
        self._quiet = 0
        self._candidate = 0
        self._floor = -120.0
        self._baseline = -120.0
        self._refractory = 0

    def reset(self) -> None:
        self.open = False
        self._arm = 0
        self._quiet = 0
        self._candidate = 0
        self._floor = -120.0
        self._baseline = -120.0
        self._refractory = 0

    def feed(
        self,
        rms_db: float,
        silence_db: float,
        release_hops: int,
        rise_db: float = 6.0,
    ) -> list[str]:
        if not self.open:
            return self._closed(rms_db, silence_db + ONSET_MARGIN_DB)
        return self._open(rms_db, silence_db, release_hops, rise_db)

    def _closed(self, rms_db: float, onset_db: float) -> list[str]:
        if rms_db < onset_db:
            self._arm = 0
            return []
        self._arm += 1
        if self._arm < self.confirm_hops:
            return []
        return self._begin(rms_db)

    def _open(self, rms_db: float, silence_db: float, release_hops: int, rise_db: float) -> list[str]:
        if rms_db < silence_db:
            self._candidate = 0
            self._quiet += 1
            self._track_floor(rms_db)
            if self._refractory > 0:
                self._refractory -= 1
            if self._quiet >= release_hops:
                return self._end()
            return []

        self._quiet = 0
        if self._refractory > 0:
            self._refractory -= 1
            self._candidate = 0
            if rms_db > self._floor:
                self._floor = rms_db
            else:
                self._track_floor(rms_db)
            return []

        if self._candidate == 0:
            if rms_db < self._floor + rise_db:
                self._track_floor(rms_db)
                return []
            self._candidate = 1
            self._baseline = self._floor
        elif rms_db < self._baseline + rise_db:
            self._candidate = 0
            self._track_floor(rms_db)
            return []
        else:
            self._candidate += 1

        if self._candidate < self.confirm_hops:
            return []
        return self._begin(rms_db)

    def acknowledge(self, rms_db: float) -> None:
        """A pitch change already started this note, so the rise is not a second one."""
        if not self.open:
            return
        self._candidate = 0
        self._quiet = 0
        self._floor = rms_db
        self._refractory = REFRACTORY_HOPS

    def _begin(self, rms_db: float) -> list[str]:
        self.open = True
        self._arm = 0
        self._quiet = 0
        self._candidate = 0
        self._floor = rms_db
        self._refractory = REFRACTORY_HOPS
        return ["onset"]

    def _end(self) -> list[str]:
        self.open = False
        self._arm = 0
        self._quiet = 0
        self._candidate = 0
        self._refractory = 0
        return ["offset"]

    def _track_floor(self, rms_db: float) -> None:
        if rms_db < self._floor:
            self._floor = rms_db
        else:
            self._floor = min(rms_db, self._floor + LEAK_DB_PER_HOP)
