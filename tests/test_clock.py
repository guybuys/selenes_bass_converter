import unittest

from midicontroller.clock import MidiClock, describe


class MidiClockTests(unittest.TestCase):
    def test_one_beat_of_ticks_reads_120_bpm(self) -> None:
        clock = MidiClock()
        clock.receive("start", 0.0)
        interval = 0.5 / 24
        for step in range(25):
            clock.receive("clock", interval * step)
        view = clock.view(interval * 24)
        self.assertTrue(view.running)
        self.assertTrue(view.fresh)
        self.assertAlmostEqual(view.bpm or 0, 120.0, delta=0.5)
        self.assertEqual(view.beat, 2)
        self.assertEqual(describe(view), "Clock 120 BPM · beat 2")

    def test_the_first_clocks_stay_on_beat_one(self) -> None:
        clock = MidiClock()
        clock.receive("start", 0.0)
        clock.receive("clock", 0.02)
        self.assertEqual(clock.view(0.02).beat, 1)
        self.assertEqual(clock.position(), (1, True))
        self.assertEqual(describe(clock.view(0.02)), "Clock running · beat 1")

    def test_stop_keeps_the_tempo(self) -> None:
        clock = MidiClock()
        interval = 0.5 / 24
        clock.receive("start", 0.0)
        for step in range(25):
            clock.receive("clock", interval * step)
        clock.receive("stop", 1.0)
        view = clock.view(1.0)
        self.assertFalse(view.running)
        self.assertAlmostEqual(view.bpm or 0, 120.0, delta=0.5)
        self.assertEqual(describe(view), "Clock stopped · 120 BPM")

    def test_a_pause_does_not_invent_a_slow_tempo(self) -> None:
        clock = MidiClock()
        interval = 0.5 / 24
        clock.receive("start", 0.0)
        for step in range(25):
            clock.receive("clock", interval * step)
        clock.receive("clock", 10.0)
        self.assertAlmostEqual(clock.view(10.0).bpm or 0, 120.0, delta=0.5)

    def test_song_position_moves_the_beat(self) -> None:
        clock = MidiClock()
        clock.receive("songpos", 1.0, pos=4)
        self.assertEqual(clock.view(1.0).beat, 2)

    def test_clock_ticks_mean_playback_is_running(self) -> None:
        clock = MidiClock()
        clock.receive("clock", 0.0)
        clock.receive("clock", 0.02)
        view = clock.view(0.02)
        self.assertTrue(view.running)
        self.assertTrue(view.fresh)

    def test_song_position_keeps_a_running_clock_fresh(self) -> None:
        clock = MidiClock()
        clock.receive("start", 0.0)
        clock.receive("clock", 0.02)
        clock.receive("songpos", 0.03, pos=0)
        view = clock.view(0.04)
        self.assertTrue(view.running)
        self.assertTrue(view.fresh)

    def test_silence_has_no_tempo(self) -> None:
        self.assertEqual(describe(MidiClock().view(0.0)), "Clock —")


if __name__ == "__main__":
    unittest.main()
