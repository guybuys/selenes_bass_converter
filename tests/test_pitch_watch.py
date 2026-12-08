import unittest

import numpy as np

from midicontroller.analyze import analyze_samples
from midicontroller.pitch_watch import BASE_HOPS, HOLD_HOPS, PitchWatch
from midicontroller.settings import Settings


class PitchWatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.watch = PitchWatch()
        self.settings = Settings(confidence=0.85, lowest_note=40, silence_db=-45)

    def feed(
        self,
        midi: float,
        confidence: float = 0.95,
        rms_db: float = -16.0,
        level_onset: bool = False,
        bright_db: float | None = None,
    ):
        return self.watch.feed(
            True, midi, confidence, rms_db, level_onset, self.settings, bright_db=bright_db
        )

    def test_a_softer_new_pitch_starts_one_note(self) -> None:
        for _ in range(HOLD_HOPS):
            self.assertEqual(self.feed(41.1), [])
        edges = []
        for _ in range(HOLD_HOPS):
            edges += self.feed(48.0)
        self.assertEqual(edges, ["onset"])
        self.assertEqual(self.feed(48.1), [])

    def test_an_octave_slip_does_not_start_a_note(self) -> None:
        for _ in range(HOLD_HOPS):
            self.feed(41.0)
        edges = []
        for _ in range(HOLD_HOPS + 4):
            edges += self.feed(53.0)
        self.assertEqual(edges, [])

    def test_a_quieter_lower_octave_starts_one_note(self) -> None:
        for _ in range(HOLD_HOPS + BASE_HOPS):
            self.feed(53.0, rms_db=-16.0, bright_db=20.0)
        edges = []
        for _ in range(HOLD_HOPS):
            edges += self.feed(41.0, rms_db=-20.5, bright_db=20.0)
        self.assertEqual(edges, ["onset"])

    def test_a_brighter_upper_octave_starts_one_note(self) -> None:
        for _ in range(HOLD_HOPS + BASE_HOPS):
            self.feed(41.0, rms_db=-16.0, bright_db=10.0)
        edges = []
        for _ in range(HOLD_HOPS):
            edges += self.feed(53.0, rms_db=-16.0, bright_db=18.0)
        self.assertEqual(edges, ["onset"])

    def test_an_octave_without_a_pluck_does_not_start_a_note(self) -> None:
        for _ in range(HOLD_HOPS + BASE_HOPS):
            self.feed(41.0, rms_db=-16.0, bright_db=12.0)
        edges = []
        for _ in range(HOLD_HOPS + 4):
            edges += self.feed(53.0, rms_db=-16.2, bright_db=13.0)
        self.assertEqual(edges, [])

    def test_one_wild_hop_does_not_start_a_note(self) -> None:
        for _ in range(HOLD_HOPS):
            self.feed(41.0)
        self.assertEqual(self.feed(48.0), [])
        self.assertEqual(self.feed(41.0), [])

    def test_a_level_onset_is_not_immediately_a_second_note(self) -> None:
        for _ in range(HOLD_HOPS):
            self.feed(41.0)
        self.assertEqual(self.feed(48.0, level_onset=True), [])
        edges = []
        for _ in range(HOLD_HOPS):
            edges += self.feed(48.0)
        self.assertEqual(edges, [])


class SofterNoteInAudioTests(unittest.TestCase):
    def test_a_quieter_second_note_is_detected(self) -> None:
        rate = 48000
        time = np.arange(rate) / rate
        loud = 0.3 * np.sin(2 * np.pi * 87.31 * time)
        soft = 0.18 * np.sin(2 * np.pi * 130.81 * time)
        audio = np.concatenate((loud[: int(0.45 * rate)], soft[: int(0.45 * rate)])).astype(np.float32)
        hops = analyze_samples(
            audio, rate, Settings(silence_db=-40, attack_db=6, confidence=0.8, lowest_note=40)
        )
        self.assertEqual([hop.edge for hop in hops if "onset" in hop.edge].count("onset"), 2)
