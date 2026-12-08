import unittest

from midicontroller.notes import analysis_window, latency_ms, level_window, note_name


class NoteNames(unittest.TestCase):
    def test_octaves(self) -> None:
        self.assertEqual(note_name(40), "E2")
        self.assertEqual(note_name(28), "E1")
        self.assertEqual(note_name(69), "A4")
        self.assertEqual(note_name(60), "C4")


class AnalysisWindow(unittest.TestCase):
    def test_window_follows_lowest_note(self) -> None:
        self.assertEqual(analysis_window(28, 48000, 256), 4096)
        self.assertEqual(analysis_window(40, 48000, 256), 2048)
        self.assertEqual(analysis_window(45, 48000, 256), 1024)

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
