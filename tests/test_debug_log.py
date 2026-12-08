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

    def test_replay_finds_each_eighth_and_one_ending(self) -> None:
        levels = [-80] + [-18] * 3 + [-32] * 16 + [-12] * 3 + [-30] * 16 + [-10] * 3 + [-70] * 4
        hops = [_hop(index, level) for index, level in enumerate(levels)]
        events = replay_events(hops, silence_db=-50, attack_db=6, release_hops=4, confirm_hops=3)
        self.assertEqual([edge for _time, edge in events], ["onset", "onset", "onset", "offset"])
        self.assertEqual(summary_line(events), "3 onsets · 1 end")
        report = format_report(hops, -50, 6, 4, confirm_hops=3)
        self.assertIn("onset", report)
        self.assertIn("3 onsets", report)
