import unittest

from midicontroller.quantize import Quantizer, grid_crossed
from midicontroller.tracker import MidiEvent


def kinds(pairs) -> list[str]:
    return [event.kind for event, _channel in pairs]


class QuantizerTests(unittest.TestCase):
    def test_off_sends_the_note_immediately(self) -> None:
        quantizer = Quantizer()
        sent = quantizer.take([MidiEvent("note_on", note=40, velocity=100)], 1, 0)
        self.assertEqual(kinds(sent), ["note_on"])

    def test_a_beat_waits_until_the_next_downbeat(self) -> None:
        quantizer = Quantizer()
        self.assertEqual(quantizer.take([MidiEvent("note_on", note=40, velocity=100)], 1, 24), [])
        self.assertEqual(quantizer.boundary(23, 24), [])
        sent = quantizer.boundary(24, 24)
        self.assertEqual(kinds(sent), ["note_on"])
        self.assertEqual(sent[0][0].note, 40)
        self.assertEqual(sent[0][1], 1)

    def test_a_bar_waits_four_beats(self) -> None:
        quantizer = Quantizer()
        quantizer.take([MidiEvent("note_on", note=40, velocity=80)], 2, 96)
        self.assertEqual(quantizer.boundary(48, 96), [])
        sent = quantizer.boundary(96, 96)
        self.assertEqual(kinds(sent), ["note_on"])
        self.assertEqual(sent[0][1], 2)

    def test_a_short_pluck_still_lasts_one_grid_step(self) -> None:
        quantizer = Quantizer()
        quantizer.take([MidiEvent("note_on", note=40, velocity=100)], 1, 24)
        quantizer.take([MidiEvent("note_off", note=40)], 1, 24)
        self.assertEqual(kinds(quantizer.boundary(24, 24)), ["note_on"])
        self.assertEqual(quantizer.boundary(36, 24), [])
        self.assertEqual(kinds(quantizer.boundary(48, 24)), ["note_off"])

    def test_a_release_after_the_note_starts_waits_for_the_next_grid(self) -> None:
        quantizer = Quantizer()
        quantizer.take([MidiEvent("note_on", note=40, velocity=100)], 1, 24)
        quantizer.boundary(24, 24)
        quantizer.take([MidiEvent("note_off", note=40)], 1, 24)
        self.assertEqual(kinds(quantizer.boundary(48, 24)), ["note_off"])

    def test_a_new_note_replaces_the_sounding_one_on_the_grid(self) -> None:
        quantizer = Quantizer()
        quantizer.take([MidiEvent("note_on", note=40, velocity=100)], 1, 48)
        quantizer.boundary(48, 48)
        quantizer.take([MidiEvent("note_off", note=40)], 1, 48)
        quantizer.take([MidiEvent("note_on", note=43, velocity=90)], 1, 48)
        sent = quantizer.boundary(96, 48)
        self.assertEqual([(event.kind, event.note) for event, _channel in sent], [("note_off", 40), ("note_on", 43)])

    def test_pitch_bend_waits_until_the_note_is_out(self) -> None:
        quantizer = Quantizer()
        quantizer.take([MidiEvent("note_on", note=40, velocity=100)], 1, 24)
        self.assertEqual(quantizer.take([MidiEvent("pitchwheel", pitch=20)], 1, 24), [])
        quantizer.boundary(24, 24)
        sent = quantizer.take([MidiEvent("pitchwheel", pitch=20)], 1, 24)
        self.assertEqual(kinds(sent), ["pitchwheel"])

    def test_a_jump_over_the_grid_still_counts_as_the_line(self) -> None:
        self.assertFalse(grid_crossed(10, 47, 48))
        self.assertTrue(grid_crossed(47, 48, 48))
        self.assertTrue(grid_crossed(47, 96, 48))
        self.assertFalse(grid_crossed(48, 49, 48))

    def test_release_stops_a_note_that_already_went_out(self) -> None:
        quantizer = Quantizer()
        quantizer.take([MidiEvent("note_on", note=40, velocity=100)], 1, 0)
        sent = quantizer.release()
        self.assertEqual([(event.kind, event.note) for event, _channel in sent], [("note_off", 40)])
        self.assertEqual(quantizer.release(), [])

    def test_turning_quantize_off_sends_the_waiting_note(self) -> None:
        quantizer = Quantizer()
        quantizer.take([MidiEvent("note_on", note=40, velocity=100)], 1, 24)
        sent = quantizer.take([], 1, 0)
        self.assertEqual(kinds(sent), ["note_on"])


if __name__ == "__main__":
    unittest.main()
