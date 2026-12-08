import unittest

import numpy as np

from midicontroller.notes import midi_to_hz
from midicontroller.yin import PitchEstimator, _difference, estimate


def _reference_difference(samples: np.ndarray) -> np.ndarray:
    half = samples.size // 2
    diff = np.zeros(half)
    for tau in range(1, half):
        delta = samples[:half] - samples[tau : tau + half]
        diff[tau] = float(np.dot(delta, delta))
    return diff


class DifferenceFunction(unittest.TestCase):
    def test_matches_the_direct_sum(self) -> None:
        rng = np.random.default_rng(0)
        samples = rng.standard_normal(128)
        np.testing.assert_allclose(_difference(samples), _reference_difference(samples), atol=1e-6)


class SinePitch(unittest.TestCase):
    def test_e2_and_a2(self) -> None:
        for midi_note, size in ((40, 2048), (45, 1024)):
            heard, confidence = estimate(_sine(midi_note, size), 48000)
            self.assertAlmostEqual(heard, midi_note, delta=0.15)
            self.assertGreater(confidence, 0.8)

    def test_silence_has_no_pitch(self) -> None:
        heard, confidence = estimate(np.zeros(2048), 48000)
        self.assertEqual(heard, 0.0)
        self.assertEqual(confidence, 0.0)

    def test_sliding_window_locks_after_it_fills(self) -> None:
        estimator = PitchEstimator(2048, 48000)
        sine = _sine(40, 2048 + 256)
        heard, confidence = 0.0, 0.0
        for start in range(0, 2048, 256):
            heard, confidence = estimator.push(sine[start : start + 256])
        self.assertAlmostEqual(heard, 40.0, delta=0.15)
        self.assertGreater(confidence, 0.8)


def _sine(midi_note: int, size: int) -> np.ndarray:
    frequency = midi_to_hz(midi_note)
    time = np.arange(size) / 48000.0
    return np.sin(2.0 * np.pi * frequency * time)


if __name__ == "__main__":
    unittest.main()
