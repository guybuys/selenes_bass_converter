import numpy as np


class Monitor:
    """Plays the bass input back out at a chosen level.

    Samples leave with the current audio block. A later crossfade can scale
    this same buffer once a MIDI note is playing, for a synth with a slow attack.
    """

    def __init__(self, volume: float = 0.0) -> None:
        self.volume = volume

    @property
    def volume(self) -> float:
        return self._volume

    @volume.setter
    def volume(self, value: float) -> None:
        self._volume = min(1.0, max(0.0, float(value)))

    def apply(self, mono: np.ndarray, out: np.ndarray, channel: int = 0) -> None:
        out.fill(0)
        if mono.size == 0 or out.size == 0 or self._volume <= 0.0:
            return
        if channel < 0 or channel >= out.shape[1]:
            return
        count = min(mono.shape[0], out.shape[0])
        out[:count, channel] = mono[:count] * self._volume
