import unittest

from midicontroller.notes import (
    analysis_window,
    cents_off,
    latency_ms,
    level_window,
    note_name,
    pitch_window,
)


class NoteNames(unittest.TestCase):
    def test_octaves(self) -> None:
        self.assertEqual(note_name(40), "E2")
        self.assertEqual(note_name(28), "E1")
        self.assertEqual(note_name(23), "B0")
        self.assertEqual(note_name(69), "A4")
        self.assertEqual(note_name(60), "C4")


class CentsOff(unittest.TestCase):
    def test_on_the_note_is_zero(self) -> None:
        self.assertEqual(cents_off(40.0), 0.0)

    def test_sharp_and_flat(self) -> None:
        self.assertAlmostEqual(cents_off(40.1), 10.0)
        self.assertAlmostEqual(cents_off(39.9), -10.0)


class AnalysisWindow(unittest.TestCase):
    def test_window_follows_lowest_note(self) -> None:
        self.assertEqual(analysis_window(28, 48000, 256), 4096)
        self.assertEqual(analysis_window(40, 48000, 256), 2048)
        self.assertEqual(analysis_window(45, 48000, 256), 1024)

    def test_the_tuner_hears_below_the_song_lowest_note(self) -> None:
        song = pitch_window(33, 48000, 256, tuner=False)
        tuning = pitch_window(33, 48000, 256, tuner=True)
        self.assertEqual(song, 2048)
        self.assertEqual(tuning, 4096)

    def test_latency_of_e2_window(self) -> None:
        window = analysis_window(40, 48000, 256)
        self.assertAlmostEqual(latency_ms(window, 48000), 2048 / 48000 * 1000.0)


class LevelWindow(unittest.TestCase):
    def test_window_covers_one_cycle_of_the_lowest_note(self) -> None:
        self.assertEqual(level_window(33, 48000, 256), 1024)
        self.assertEqual(level_window(28, 48000, 256), 2048)
        self.assertEqual(level_window(52, 48000, 256), 512)


if __name__ == "__main__":
    unittest.main()
