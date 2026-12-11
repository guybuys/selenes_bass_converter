import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from midicontroller.engine import Engine
from midicontroller.notes import parse_note_name, parse_sequence
from midicontroller.sequence import REST_TICKS, START_HOLD_HOPS, Sequencer
from midicontroller.settings import Settings
from midicontroller.tracker import MidiEvent


class SequenceParserTests(unittest.TestCase):
    def test_the_osmosis_line_is_eight_notes(self) -> None:
        notes = parse_sequence("D2 E2 A2 F2 D2 E2 A2 A2")
        self.assertEqual(notes, (38, 40, 45, 41, 38, 40, 45, 45))

    def test_an_octave_name_and_a_flat_read_as_midi(self) -> None:
        self.assertEqual(parse_note_name("D3"), 50)
        self.assertEqual(parse_note_name("Eb2"), 39)
        self.assertIsNone(parse_note_name("nope"))


def hold_steady(line: Sequencer, note: int) -> None:
    for _ in range(START_HOLD_HOPS):
        line.hold(note)


class SequencerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.line = Sequencer()
        self.line.use((38, 40, 45, 41))

    def test_the_first_note_must_still_be_sounding_at_the_grid(self) -> None:
        self.assertTrue(self.line.hear(50))
        self.assertEqual(self.line.step(100), [])
        self.line.hold(50)
        self.line.hold(None)
        self.assertEqual(self.line.step(100), [])
        hold_steady(self.line, 50)
        self.assertEqual(self.line.status(), "Sequence armed")
        sent = self.line.step(100)
        self.assertEqual([(event.kind, event.note, event.velocity) for event in sent], [("note_on", 38, 100)])
        self.assertEqual(self.line.status(), "Sequence playing")

    def test_a_later_note_can_arrive_anywhere_in_the_step(self) -> None:
        hold_steady(self.line, 38)
        self.line.step(90)
        self.assertTrue(self.line.hear(52))
        sent = self.line.step(90)
        self.assertEqual([(event.kind, event.note) for event in sent], [("note_off", 38), ("note_on", 40)])

    def test_the_same_written_note_retriggers(self) -> None:
        line = Sequencer()
        line.use((45, 45))
        hold_steady(line, 45)
        line.step(100)
        line.hear(57)
        sent = line.step(100)
        self.assertEqual([(event.kind, event.note) for event in sent], [("note_off", 45), ("note_on", 45)])

    def test_a_short_wrong_reading_keeps_the_line_moving(self) -> None:
        hold_steady(self.line, 38)
        self.line.step(100)
        self.assertTrue(self.line.hear(43))
        self.line.hold(43)
        sent = self.line.step(100)
        self.assertEqual(sent[-1].note, 40)
        self.assertTrue(self.line.running)

    def test_a_late_first_note_skips_ahead_to_the_second(self) -> None:
        grid = 48
        for _ in range(START_HOLD_HOPS):
            self.line.hold(38, tick=10, grid=grid)
        self.assertEqual(self.line.lit_index, 1)
        self.assertEqual(self.line.status(), "Sequence armed")
        sent = self.line.step(100, grid)
        self.assertEqual([(event.kind, event.note) for event in sent], [("note_on", 40)])
        self.assertEqual(self.line.lit_index, 1)
        self.assertTrue(self.line.running)

    def test_a_first_note_ahead_of_the_bar_still_starts_at_the_beginning(self) -> None:
        grid = 48
        for _ in range(START_HOLD_HOPS):
            self.line.hold(38, tick=40, grid=grid)
        self.assertEqual(self.line.lit_index, 0)
        sent = self.line.step(100, grid)
        self.assertEqual(sent[-1].note, 38)

    def test_a_gap_after_the_start_still_plays_on_the_grid(self) -> None:
        hold_steady(self.line, 38)
        self.line.hold(None)
        self.assertEqual(self.line.status(), "Sequence armed")
        sent = self.line.step(100)
        self.assertEqual(sent[-1].note, 38)
        self.assertEqual(self.line.status(), "Sequence playing")

    def test_the_line_keeps_counting_when_the_bass_is_still_on_the_previous_note(self) -> None:
        hold_steady(self.line, 38)
        self.line.step(100)
        sent = self.line.step(100)
        self.assertEqual([(event.kind, event.note) for event in sent], [("note_off", 38), ("note_on", 40)])
        self.assertTrue(self.line.running)

    def test_a_stable_other_note_stops_and_waits_for_the_first_step(self) -> None:
        hold_steady(self.line, 38)
        self.line.step(100)
        for _ in range(START_HOLD_HOPS):
            events, live = self.line.hold(43)
            self.assertEqual(events, [])
            self.assertIsNone(live)
            self.assertTrue(self.line.running)
        sent = self.line.step(100)
        self.assertEqual([(event.kind, event.note) for event in sent], [("note_off", 38)])
        self.assertEqual(self.line.take_live(), 43)
        self.assertFalse(self.line.running)
        self.assertIsNone(self.line.lit_index)
        self.assertEqual(self.line.status(), "Sequence waiting")

    def test_half_a_bar_of_rest_resets_the_line(self) -> None:
        for _ in range(START_HOLD_HOPS):
            self.line.hold(38, tick=10)
        self.line.step(100)
        events, live = self.line.hold(None, tick=10 + REST_TICKS - 1)
        self.assertEqual(events, [])
        self.assertIsNone(live)
        self.assertTrue(self.line.running)
        events, live = self.line.hold(None, tick=10 + REST_TICKS)
        self.assertEqual([(event.kind, event.note) for event in events], [("note_off", 38)])
        self.assertIsNone(live)
        self.assertFalse(self.line.running)
        self.assertEqual(self.line.lit_index, None)

    def test_a_silent_half_bar_does_not_play_the_next_note(self) -> None:
        for _ in range(START_HOLD_HOPS):
            self.line.hold(38, tick=0)
        self.line.step(100, tick=0)
        self.line.hold(None, tick=0)
        sent = self.line.step(100, tick=REST_TICKS)
        self.assertEqual([(event.kind, event.note) for event in sent], [("note_off", 38)])
        self.assertFalse(self.line.running)

    def test_a_held_note_confirms_the_same_pitch_again(self) -> None:
        line = Sequencer()
        line.use((45, 45))
        hold_steady(line, 45)
        line.step(100)
        line.hold(57)
        sent = line.step(100)
        self.assertEqual([(event.kind, event.note) for event in sent], [("note_off", 45), ("note_on", 45)])
        self.assertTrue(line.running)

    def test_a_held_previous_note_plays_the_written_one(self) -> None:
        line = Sequencer()
        line.use((45, 38))
        hold_steady(line, 45)
        line.step(100)
        line.hold(45)
        sent = line.step(100)
        self.assertEqual([(event.kind, event.note) for event in sent], [("note_off", 45), ("note_on", 38)])
        self.assertTrue(line.running)

    def test_the_lit_step_is_the_one_sounding(self) -> None:
        self.assertIsNone(self.line.lit_index)
        hold_steady(self.line, 38)
        self.assertEqual(self.line.lit_index, 0)
        self.line.step(100)
        self.assertEqual(self.line.lit_index, 0)
        self.line.hear(40)
        self.line.step(100)
        self.assertEqual(self.line.lit_index, 1)
        self.line.reset()
        self.assertIsNone(self.line.lit_index)

    def test_the_line_loops(self) -> None:
        hold_steady(self.line, 38)
        self.line.step(100)
        sent = []
        for note in (40, 45, 41, 38):
            hold_steady(self.line, note)
            sent = self.line.step(100)
        self.assertEqual(sent[-1].note, 38)
        self.assertTrue(self.line.running)


class SequenceEngineTests(unittest.TestCase):
    def test_a_matching_note_is_held_until_the_grid(self) -> None:
        engine = Engine(
            Settings(
                active_mode=1,
                mode1_sequence="D2 E2",
                mode1_sequence_on=True,
                mode1_velocity=100,
                quantize="two",
            )
        )
        sent = []
        engine._midi.send = lambda events, channel: sent.extend(
            (channel, event.kind, event.note) for event in events
        )
        try:
            now = time.monotonic()
            engine._clock.receive("start", now)
            engine._clock.receive("clock", now)
            engine._clock._ticks = 40
            for _ in range(START_HOLD_HOPS):
                engine._route_pitched([], engine.settings, held=50)
            self.assertEqual(sent, [])
            engine._clock._ticks = 47
            engine._on_clock(SimpleNamespace(type="clock"))
            self.assertEqual(sent, [(1, "note_on", 38)])
        finally:
            engine.shutdown()

    def test_the_line_stays_saved_while_sequence_is_off(self) -> None:
        engine = Engine(
            Settings(
                active_mode=1,
                mode1_sequence="D2 E2",
                mode1_sequence_on=False,
                quantize="two",
            )
        )
        sent = []
        engine._midi.send = lambda events, channel: sent.extend(events)
        try:
            now = time.monotonic()
            engine._clock.receive("start", now)
            engine._clock.receive("clock", now)
            engine._route_pitched([MidiEvent("note_on", note=50, velocity=100)], engine.settings)
            self.assertEqual(engine.sequence_status(), "")
            engine._clock._ticks = 47
            engine._on_clock(SimpleNamespace(type="clock"))
            self.assertEqual([(event.kind, event.note) for event in sent], [("note_on", 50)])
        finally:
            engine.shutdown()

    def test_panic_releases_the_note_and_does_not_select_a_song(self) -> None:
        engine = Engine(Settings(active_mode=1, mode1_sequence="D2", mode1_sequence_on=True))
        sent = []
        engine._midi.send = lambda events, channel: sent.extend(events)
        engine._midi.silence = lambda channel: sent.append(MidiEvent("silence"))
        engine._midi.forward = lambda message: sent.append(message)
        engine.set_midi_monitor(True)
        try:
            engine._sequence.use((38,))
            hold_steady(engine._sequence, 38)
            self.assertEqual(engine._sequence.step(100)[-1].kind, "note_on")
            engine._on_clock(SimpleNamespace(type="control_change", control=123, value=0, channel=0))
            self.assertIsNone(engine.patch_program)
            self.assertFalse(engine._sequence.running)
            self.assertIn("clock  CC 123 = 0 ch 1", engine.midi_log())
            self.assertTrue(any(getattr(event, "kind", "") == "note_off" for event in sent))
        finally:
            engine.shutdown()

    def test_the_midi_monitor_writes_each_line_to_a_csv(self) -> None:
        engine = Engine(Settings())
        try:
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "midi.csv"
                engine.set_midi_monitor(True, path)
                engine._on_clock(SimpleNamespace(type="program_change", program=4, channel=0))
                text = path.read_text(encoding="utf-8")
            self.assertIn("time,source,message", text)
            self.assertIn("clock,PC 5 ch 1", text)
        finally:
            engine.shutdown()

    def test_a_part_program_resets_the_line_to_the_first_step(self) -> None:
        engine = Engine(
            Settings(
                active_mode=1,
                mode1_pc=13,
                mode1_sequence="D2 E2",
                mode1_sequence_on=True,
            )
        )
        try:
            now = time.monotonic()
            engine._clock.receive("start", now)
            engine._clock.receive("clock", now)
            engine._sequence.use((38, 40))
            hold_steady(engine._sequence, 38)
            self.assertEqual(engine._sequence.step(100)[-1].kind, "note_on")
            engine._on_pedal(SimpleNamespace(type="program_change", program=12))
            self.assertEqual(engine.settings.active_mode, 1)
            self.assertFalse(engine._sequence.running)
            self.assertIsNone(engine._sequence.lit_index)
            self.assertEqual(engine.sequence_status(), "Sequence waiting")
        finally:
            engine.shutdown()

    def test_a_song_position_jump_keeps_counting(self) -> None:
        engine = Engine(
            Settings(active_mode=1, mode1_sequence="D2 E2", mode1_sequence_on=True, quantize="two")
        )
        sent = []
        engine._midi.send = lambda events, channel: sent.extend(events)
        engine._midi.silence = lambda channel: None
        try:
            now = time.monotonic()
            engine._clock.receive("start", now)
            engine._clock.receive("clock", now)
            engine._clock._ticks = 40
            for _ in range(START_HOLD_HOPS):
                engine._route_pitched([], engine.settings, held=38)
            engine._clock._ticks = 47
            engine._on_clock(SimpleNamespace(type="clock"))
            self.assertEqual(sent[-1].note, 38)
            sent.clear()
            engine._clock._ticks = 90
            engine._route_pitched([], engine.settings, held=38)
            engine._clock._ticks = 50
            engine._on_clock(SimpleNamespace(type="songpos", pos=16))
            self.assertEqual(
                [(event.kind, event.note) for event in sent],
                [("note_off", 38), ("note_on", 40)],
            )
            self.assertTrue(engine._sequence.running)
        finally:
            engine.shutdown()


if __name__ == "__main__":
    unittest.main()
