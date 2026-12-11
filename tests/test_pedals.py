import unittest
from types import SimpleNamespace

import numpy as np

from midicontroller.engine import Engine
from midicontroller.pedals import pedal_action
from midicontroller.settings import Settings


class PedalActionTests(unittest.TestCase):
    def test_each_program_selects_its_mode(self) -> None:
        programs = (4, 9, 12)
        self.assertEqual(pedal_action(4, programs), 1)
        self.assertEqual(pedal_action(9, programs), 2)
        self.assertEqual(pedal_action(12, programs), 3)

    def test_other_programs_go_on_to_mainstage(self) -> None:
        self.assertIsNone(pedal_action(1, (4, 9, 12)))
        self.assertIsNone(pedal_action(4, (0, 0, 0)))

    def test_a_repeated_number_is_not_swallowed(self) -> None:
        self.assertIsNone(pedal_action(4, (4, 4, 9)))
        self.assertEqual(pedal_action(9, (4, 4, 9)), 3)

    def test_the_pedal_changes_mode_and_is_not_forwarded(self) -> None:
        engine = Engine(Settings(active_mode=2, mode1_pc=6, mode2_pc=7))
        forwarded = []
        engine._midi.forward = forwarded.append
        try:
            engine._on_pedal(SimpleNamespace(type="program_change", program=5))
            self.assertEqual(engine.settings.active_mode, 1)
            self.assertEqual(engine.settings.repeat_from, 3)
            self.assertEqual(engine.last_program, 6)
            self.assertEqual(forwarded, [])
            engine._on_pedal(SimpleNamespace(type="program_change", program=0))
            self.assertEqual(len(forwarded), 1)
        finally:
            engine.shutdown()

    def test_a_mode_change_releases_the_note_on_its_own_channel(self) -> None:
        engine = Engine(Settings(active_mode=1, mode1_channel=4, mode2_channel=9, mode2_velocity=127))
        sent = []
        engine._midi.send = lambda events, channel: sent.append((channel, [event.kind for event in events]))
        engine._midi.silence = lambda channel: sent.append((channel, ["silence"]))
        engine._voice.note = 41
        try:
            engine.select_mode(2)
            self.assertEqual(sent[0], (4, ["note_off"]))
            self.assertEqual(sent[1], (4, ["silence"]))
            self.assertEqual(engine.settings.midi_channel, 9)
            self.assertEqual(engine.settings.velocity, 127)
            self.assertIsNone(engine._voice.note)
        finally:
            engine.shutdown()

    def test_a_part_program_on_the_clock_does_not_select_a_song(self) -> None:
        engine = Engine(Settings(mode1_pc=13, mode2_pc=14, mode3_pc=15))
        try:
            engine._on_clock(SimpleNamespace(type="program_change", program=12))
            self.assertIsNone(engine.patch_program)
            engine._on_clock(SimpleNamespace(type="program_change", program=0))
            self.assertEqual(engine.patch_program, 1)
        finally:
            engine.shutdown()

    def test_a_clock_program_is_kept_for_the_song_list(self) -> None:
        engine = Engine(Settings())
        try:
            engine._on_clock(SimpleNamespace(type="program_change", program=6))
            self.assertEqual(engine.patch_program, 7)
            engine._on_clock(SimpleNamespace(type="clock"))
            self.assertEqual(engine.patch_program, 7)
        finally:
            engine.shutdown()

    def test_an_empty_patch_sends_no_note(self) -> None:
        engine = Engine(Settings(sends_midi=False))
        sent = []
        engine._midi.send = lambda events, channel: sent.extend(events)
        engine._level = SimpleNamespace(push=lambda block: -80.0, reset=lambda: None)
        engine._pitch = SimpleNamespace(push=lambda block: (0.0, 0.0))
        engine._gate = SimpleNamespace(
            open=False, feed=lambda *args: [], acknowledge=lambda rms: None, reset=lambda: None
        )
        engine._watch = SimpleNamespace(feed=lambda *args, **kwargs: [], reset=lambda: None)
        engine._window = 2048
        try:
            engine._process_hop(np.zeros(256, dtype=np.float32), engine.settings, "")
            self.assertEqual(sent, [])
        finally:
            engine.shutdown()


if __name__ == "__main__":
    unittest.main()
