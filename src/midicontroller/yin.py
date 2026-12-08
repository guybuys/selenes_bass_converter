import math

import numpy as np

# Same absolute threshold as YIN / aubio yinfast.
THRESHOLD = 0.15


class PitchEstimator:
    """Sliding-window YIN. Each push adds one hop and returns a fractional MIDI note."""

    def __init__(self, window: int, sample_rate: int) -> None:
        self.sample_rate = sample_rate
        self._buf = np.zeros(window, dtype=np.float64)

    def push(self, hop: np.ndarray) -> tuple[float, float]:
        hop = np.asarray(hop, dtype=np.float64).reshape(-1)
        count = hop.size
        if count >= self._buf.size:
            self._buf[:] = hop[-self._buf.size :]
        else:
            self._buf[:-count] = self._buf[count:]
            self._buf[-count:] = hop
        return estimate(self._buf, self.sample_rate)


def estimate(samples: np.ndarray, sample_rate: int, threshold: float = THRESHOLD) -> tuple[float, float]:
    samples = np.asarray(samples, dtype=np.float64)
    half = samples.size // 2
    if half < 4:
        return 0.0, 0.0
    samples = samples[: 2 * half]
    cmnd = _cumulative_difference(_difference(samples))
    tau_min = max(2, int(sample_rate / 2500))
    tau_max = half - 2
    if tau_max <= tau_min:
        return 0.0, 0.0

    period = _first_dip(cmnd, tau_min, tau_max, threshold)
    if period is None:
        return 0.0, 0.0

    refined = _parabolic(cmnd, period)
    if refined <= 0:
        return 0.0, 0.0
    frequency = sample_rate / refined
    midi = 69.0 + 12.0 * math.log2(frequency / 440.0)
    confidence = float(min(1.0, max(0.0, 1.0 - cmnd[period])))
    return midi, confidence


def _difference(samples: np.ndarray) -> np.ndarray:
    half = samples.size // 2
    window = samples[:half]
    correlation = _correlate(samples, window)
    sum_left = float(np.dot(window, window))
    cumulative = np.cumsum(samples * samples)
    sum_right = np.empty(half)
    sum_right[0] = cumulative[half - 1]
    sum_right[1:] = cumulative[half : 2 * half - 1] - cumulative[: half - 1]
    diff = sum_left + sum_right - 2.0 * correlation
    diff[0] = 0.0
    np.maximum(diff, 0.0, out=diff)
    return diff


def _correlate(samples: np.ndarray, window: np.ndarray) -> np.ndarray:
    size = 1
    while size < samples.size + window.size:
        size *= 2
    product = np.fft.rfft(samples, size) * np.conj(np.fft.rfft(window, size))
    return np.fft.irfft(product, size)[: window.size].real


def _cumulative_difference(diff: np.ndarray) -> np.ndarray:
    cmnd = np.ones_like(diff)
    running = 0.0
    for tau in range(1, diff.size):
        running += diff[tau]
        cmnd[tau] = diff[tau] * tau / running if running > 1e-12 else 1.0
    return cmnd


def _first_dip(cmnd: np.ndarray, tau_min: int, tau_max: int, threshold: float) -> int | None:
    tau = tau_min
    while tau < tau_max:
        if cmnd[tau] < threshold:
            while tau + 1 < tau_max and cmnd[tau + 1] < cmnd[tau]:
                tau += 1
            return tau
        tau += 1
    return None


def _parabolic(cmnd: np.ndarray, period: int) -> float:
    left, center, right = cmnd[period - 1], cmnd[period], cmnd[period + 1]
    denom = 2.0 * (left - 2.0 * center + right)
    if denom == 0.0:
        return float(period)
    return period + (left - right) / denom
