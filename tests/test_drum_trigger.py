import unittest

from midicontroller.drum_trigger import HOLD_HOPS, DrumTrigger
from midicontroller.engine import Engine
from midicontroller.settings import Settings


class DrumTriggerTests(unittest.TestCase):
    def test_a_quiet_hop_stays_dark_and_sends_nothing(self) -> None:
        drum = DrumTrigger()
        self.assertEqual(drum.feed(0.01, -18.0, True, 36, 100), [])
        self.assertEqual(drum.lamp(), "off")

    def test_a_hit_that_is_forwarded_lights_sent_and_plays(self) -> None:
        drum = DrumTrigger()
        events = drum.feed(0.5, -18.0, True, 36, 100)
        self.assertEqual([(event.kind, event.note) for event in events], [("note_on", 36)])
        self.assertEqual(drum.lamp(), "sent")
        self.assertEqual(drum.feed(0.5, -18.0, True, 36, 100), [])

    def test_a_hit_that_is_held_back_lights_red_and_stays_silent(self) -> None:
        drum = DrumTrigger()
        self.assertEqual(drum.feed(0.5, -18.0, False, 38, 100), [])
        self.assertEqual(drum.lamp(), "held")

    def test_the_note_ends_after_the_hit_and_the_lamp_goes_out(self) -> None:
        drum = DrumTrigger()
        drum.feed(0.5, -18.0, True, 36, 100)
        offs = []
        for _ in range(HOLD_HOPS):
            offs.extend(drum.feed(0.0, -18.0, True, 36, 100))
        self.assertEqual([(event.kind, event.note) for event in offs], [("note_off", 36)])
        self.assertEqual(drum.lamp(), "off")

    def test_a_click_sends_the_chosen_note_at_the_hit_velocity(self) -> None:
        engine = Engine(Settings(active_mode=1, mode1_velocity=90, kick_note=36, snare_note=37))
        sent = []
        engine._midi.send = lambda events, channel: sent.extend(
            (channel, event.kind, event.note, event.velocity) for event in events
        )
        try:
            engine.preview_drum("snare")
            self.assertEqual(sent, [(10, "note_on", 37, 90)])
            engine._preview["snare"] = (37, 0.0)
            engine.poll_previews()
            self.assertEqual(sent[-1], (10, "note_off", 37, 0))
        finally:
            engine.shutdown()
