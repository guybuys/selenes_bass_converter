import tempfile
import unittest
from pathlib import Path

from midicontroller.debug_log import (
    DebugHop,
    TakeMeta,
    TakeWriter,
    format_report,
    load_take,
    replay_events,
    summary_line,
)


def _hop(index: int, level: float) -> DebugHop:
    return DebugHop(
        time_s=index * 256 / 48000,
        rms_db=level,
        peak=0.1,
        midi=40.0,
        confidence=0.9,
        gate_open=False,
        edge="",
    )


class DebugLogTests(unittest.TestCase):
    def test_roundtrip_keeps_the_hops_and_the_thresholds(self) -> None:
        hops = [_hop(0, -70), _hop(1, -18)]
        hops[1] = DebugHop(hops[1].time_s, -18, 0.2, 40, 0.91, True, "onset")
        meta = TakeMeta(silence_db=-48, attack_db=5.5, release_hops=8)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "take.csv"
            writer = TakeWriter(path, meta)
            writer.write(hops)
            writer.close()
            loaded_meta, loaded = load_take(path)
        self.assertEqual(loaded_meta.silence_db, -48)
        self.assertEqual(loaded_meta.attack_db, 5.5)
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[1].edge, "onset")
        self.assertTrue(loaded[1].gate_open)
        self.assertAlmostEqual(loaded[1].rms_db, -18)
        self.assertEqual(loaded[1].clock_tick, 0)
        self.assertFalse(loaded[1].clock_running)

    def test_clock_tick_roundtrips_and_old_files_stay_readable(self) -> None:
        hop = DebugHop(
            time_s=0.1,
            rms_db=-20,
            peak=0.2,
            midi=38,
            confidence=0.95,
            gate_open=True,
            edge="onset",
            clock_tick=48,
            clock_running=True,
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "take.csv"
            writer = TakeWriter(path, TakeMeta())
            writer.write([hop])
            writer.close()
            _meta, loaded = load_take(path)
            old = Path(folder) / "old.csv"
            old.write_text(
                "# sample_rate=48000 hop_size=256 silence_db=-50.0 attack_db=6.0 "
                "release_hops=8 confidence=0.75 lowest_note=40\n"
                "time_s,rms_db,peak,midi,confidence,gate_open,edge\n"
                "0.0000,-70.00,0.10000,40.00,0.900,0,\n",
                encoding="utf-8",
            )
            _meta, legacy = load_take(old)
        self.assertEqual(loaded[0].clock_tick, 48)
        self.assertTrue(loaded[0].clock_running)
        self.assertEqual(legacy[0].clock_tick, 0)
        self.assertFalse(legacy[0].clock_running)

    def test_replay_finds_each_eighth_and_one_ending(self) -> None:
        levels = [-80] + [-18] * 3 + [-32] * 16 + [-12] * 3 + [-30] * 16 + [-10] * 3 + [-70] * 4
        hops = [_hop(index, level) for index, level in enumerate(levels)]
        events = replay_events(hops, silence_db=-50, attack_db=6, release_hops=4, confirm_hops=3)
        self.assertEqual([edge for _time, edge in events], ["onset", "onset", "onset", "offset"])
        self.assertEqual(summary_line(events), "3 onsets · 1 end")
        report = format_report(hops, -50, 6, 4, confirm_hops=3)
        self.assertIn("onset", report)
        self.assertIn("3 onsets", report)
