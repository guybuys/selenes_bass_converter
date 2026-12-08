import unittest
from dataclasses import replace

from midicontroller.settings import Settings
from midicontroller.tracker import Frame, NoteTracker


def loud(midi: float, confidence: float = 0.9, rms_db: float = -20.0) -> Frame:
    return Frame(midi=midi, confidence=confidence, rms_db=rms_db)


class TrackerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = Settings(
            attack_hops=1, release_hops=1, bend_semitones=2, octave=0, pitch_bend=True
        )
        self.tracker = NoteTracker()

    def kinds(self, frame: Frame, settings: Settings | None = None) -> list[str]:
        events = self.tracker.feed(frame, settings or self.settings)
        return [event.kind for event in events]

    def test_silence_sends_nothing(self) -> None:
        self.assertEqual(self.kinds(loud(0.0, rms_db=-80.0)), [])

    def test_note_on_then_bend_without_retrigger(self) -> None:
        first = self.tracker.feed(loud(40.0), self.settings)
        self.assertEqual([event.kind for event in first], ["pitchwheel", "note_on"])
        self.assertEqual(first[-1].note, 40)
        second = self.tracker.feed(loud(41.0), self.settings)
        self.assertEqual([event.kind for event in second], ["pitchwheel"])
        self.assertEqual(self.tracker.current, 40)
        self.assertAlmostEqual(second[0].pitch, 4096, delta=1)
        self.assertAlmostEqual(self.tracker.bend_cents, 100.0)

    def test_bend_stays_inside_range_past_the_semitone_edge(self) -> None:
        self.tracker.feed(loud(40.0), self.settings)
        events = self.tracker.feed(loud(42.3), self.settings)
        self.assertEqual([event.kind for event in events], ["pitchwheel"])
        self.assertEqual(self.tracker.current, 40)
        self.assertAlmostEqual(self.tracker.bend_cents, 200.0)

    def test_jump_beyond_range_starts_a_new_note(self) -> None:
        self.tracker.feed(loud(40.0), self.settings)
        events = self.tracker.feed(loud(44.4), self.settings)
        self.assertEqual([event.kind for event in events], ["note_off", "pitchwheel", "note_on"])
        self.assertEqual(events[0].note, 40)
        self.assertEqual(events[-1].note, 44)
        self.assertAlmostEqual(self.tracker.bend_cents, 40.0)

    def test_octave_shifts_the_outgoing_note(self) -> None:
        settings = replace(self.settings, octave=-1)
        events = self.tracker.feed(loud(40.0), settings)
        self.assertEqual(events[-1].note, 28)

    def test_subharmonic_below_lowest_note_is_ignored(self) -> None:
        settings = replace(self.settings, lowest_note=40)
        self.assertEqual(self.kinds(loud(28.0), settings), [])
        self.assertIsNone(self.tracker.current)

    def test_release_waits_for_consecutive_quiet_hops(self) -> None:
        settings = replace(self.settings, release_hops=3)
        self.tracker.feed(loud(40.0), settings)
        quiet = loud(0.0, confidence=0.0, rms_db=-80.0)
        self.assertEqual(self.kinds(quiet, settings), [])
        self.assertEqual(self.kinds(quiet, settings), [])
        released = self.tracker.feed(quiet, settings)
        self.assertIn("note_off", [event.kind for event in released])
        self.assertIsNone(self.tracker.current)

    def test_attack_waits_before_the_first_note(self) -> None:
        settings = replace(self.settings, attack_hops=2)
        self.assertEqual(self.kinds(loud(40.0), settings), [])
        self.assertIsNone(self.tracker.current)
        events = self.tracker.feed(loud(40.2), settings)
        self.assertEqual(events[-1].kind, "note_on")
        self.assertEqual(events[-1].note, 40)

    def test_low_confidence_does_not_start_a_note(self) -> None:
        self.assertEqual(self.kinds(loud(40.0, confidence=0.2)), [])

    def test_pitch_bend_off_sends_notes_only(self) -> None:
        settings = replace(self.settings, pitch_bend=False)
        first = self.tracker.feed(loud(40.0), settings)
        self.assertEqual([event.kind for event in first], ["note_on"])
        self.assertEqual(self.kinds(loud(40.4), settings), [])
        self.assertEqual(self.tracker.current, 40)
        changed = self.tracker.feed(loud(41.0), settings)
        self.assertEqual([event.kind for event in changed], ["note_off", "note_on"])
        self.assertEqual(changed[-1].note, 41)
        self.assertFalse(any(event.kind == "pitchwheel" for event in first + changed))

    def test_attack_jitter_does_not_start_extra_notes(self) -> None:
        settings = replace(self.settings, pitch_bend=False, attack_hops=4)
        notes = []
        for midi in (52.0, 47.0, 40.2, 40.0, 40.1, 39.8, 40.3):
            for event in self.tracker.feed(loud(midi), settings):
                if event.kind == "note_on":
                    notes.append(event.note)
        self.assertEqual(notes, [40])

    def test_one_wild_hop_does_not_retrigger(self) -> None:
        settings = replace(self.settings, pitch_bend=False, attack_hops=4)
        for _ in range(4):
            self.tracker.feed(loud(40.0), settings)
        self.assertEqual(self.tracker.current, 40)
        self.assertEqual(self.kinds(loud(52.0), settings), [])
        self.assertEqual(self.kinds(loud(40.1), settings), [])
        self.assertEqual(self.tracker.current, 40)

    def test_a_pitch_that_stays_does_change_note(self) -> None:
        settings = replace(self.settings, pitch_bend=False, attack_hops=3)
        for _ in range(3):
            self.tracker.feed(loud(40.0), settings)
        self.tracker.feed(loud(43.0), settings)
        self.tracker.feed(loud(43.1), settings)
        changed = self.tracker.feed(loud(43.0), settings)
        self.assertEqual([event.kind for event in changed], ["note_off", "note_on"])
        self.assertEqual(changed[-1].note, 43)


if __name__ == "__main__":
    unittest.main()
