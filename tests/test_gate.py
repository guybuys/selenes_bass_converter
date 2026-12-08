import unittest

from midicontroller.gate import NoteGate


class NoteGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = NoteGate(confirm_hops=3)
        self.silence = -50.0
        self.release = 4

    def feed(self, level: float) -> list[str]:
        return self.gate.feed(level, self.silence, self.release)

    def test_a_held_note_onsets_once(self) -> None:
        self.assertEqual(self.feed(-80), [])
        self.assertEqual(self.feed(-20), [])
        self.assertEqual(self.feed(-20), [])
        self.assertEqual(self.feed(-20), ["onset"])
        self.assertEqual(self.feed(-18), [])
        self.assertEqual(self.feed(-22), [])
        self.assertTrue(self.gate.open)

    def test_a_mute_click_after_the_note_does_not_onset(self) -> None:
        for _ in range(3):
            self.feed(-20)
        for _ in range(4):
            self.feed(-70)
        self.assertFalse(self.gate.open)
        self.assertEqual(self.feed(-12), [])
        self.assertEqual(self.feed(-14), [])
        self.assertEqual(self.feed(-75), [])
        self.assertFalse(self.gate.open)

    def test_a_thump_during_the_release_does_not_split_the_note(self) -> None:
        for _ in range(3):
            self.feed(-20)
        self.assertEqual(self.feed(-65), [])
        self.assertEqual(self.feed(-65), [])
        self.assertEqual(self.feed(-12), [])
        self.assertTrue(self.gate.open)
        ends = []
        for _ in range(4):
            ends += self.feed(-70)
        self.assertEqual(ends, ["offset"])

    def test_a_new_note_after_a_rest_onsets_once(self) -> None:
        for _ in range(3):
            self.feed(-20)
        for _ in range(4):
            self.feed(-70)
        starts = []
        for _ in range(3):
            starts += self.feed(-20)
        self.assertEqual(starts, ["onset"])

    def test_eighth_notes_each_onset_once_and_the_rest_ends_once(self) -> None:
        for _ in range(3):
            self.feed(-18)
        for _ in range(8):
            self.assertEqual(self.feed(-32), [])
        second = []
        for _ in range(3):
            second += self.feed(-14)
        self.assertEqual(second, ["onset"])
        self.assertTrue(self.gate.open)
        for _ in range(8):
            self.assertEqual(self.feed(-30), [])
        third = []
        for _ in range(3):
            third += self.feed(-12)
        self.assertEqual(third, ["onset"])
        ends = []
        for _ in range(4):
            ends += self.feed(-70)
        self.assertEqual(ends, ["offset"])
        self.assertFalse(self.gate.open)

    def test_a_level_wobble_does_not_split_the_note(self) -> None:
        for _ in range(3):
            self.feed(-20)
        for level in (-22, -18, -23, -19, -21, -17, -20):
            self.assertEqual(self.feed(level), [])
        self.assertTrue(self.gate.open)

    def test_a_mute_bump_while_the_note_decays_does_not_onset(self) -> None:
        for _ in range(3):
            self.feed(-20)
        for _ in range(6):
            self.feed(-28)
        self.assertEqual(self.feed(-8), [])
        self.assertEqual(self.feed(-8), [])
        self.assertEqual(self.feed(-28), [])
        self.assertTrue(self.gate.open)

    def test_a_slow_swell_stays_one_note(self) -> None:
        for _ in range(3):
            self.feed(-30)
        edges: list[str] = []
        level = -30.0
        for _ in range(48):
            level += 0.25
            edges += self.feed(level)
        self.assertEqual(edges, [])
        self.assertTrue(self.gate.open)
