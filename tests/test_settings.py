import json
import tempfile
import unittest
from pathlib import Path

from midicontroller.settings import Settings, load_settings, save_settings, settings_from_dict


class SettingsStore(unittest.TestCase):
    def test_roundtrip_clamps_to_the_live_ranges(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            save_settings(
                Settings(octave=9, bend_semitones=40, lowest_note=40, device_name="Fireface UC"),
                path,
            )
            loaded = load_settings(path)
        self.assertEqual(loaded.octave, 2)
        self.assertEqual(loaded.bend_semitones, 12)
        self.assertEqual(loaded.device_name, "Fireface UC")
        self.assertEqual(loaded.sample_rate, 48000)
        self.assertTrue(loaded.repeat_octave)
        self.assertEqual(loaded.monitor_volume, 0.0)

    def test_repeat_octave_can_be_turned_off(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            save_settings(Settings(active_mode=2, mode2_octave="off"), path)
            self.assertFalse(load_settings(path).repeat_octave)

    def test_corrupt_file_falls_back_to_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text("{", encoding="utf-8")
            self.assertEqual(load_settings(path), Settings())

    def test_an_old_file_becomes_three_modes(self) -> None:
        loaded = settings_from_dict(
            {
                "repeat_octave": False,
                "velocity": 90,
                "midi_channel": 4,
                "prechorus_pc": 6,
                "chorus_pc": 7,
                "repeat_from": 3,
            }
        )
        self.assertEqual(loaded.active_mode, 1)
        self.assertEqual(loaded.mode1_octave, "off")
        self.assertEqual(loaded.mode1_pc, 6)
        self.assertEqual(loaded.mode2_pc, 7)
        self.assertEqual(loaded.velocity, 90)
        self.assertEqual(loaded.midi_channel, 4)
        self.assertFalse(loaded.repeat_octave)

    def test_monitor_volume_stays_between_silent_and_unity(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            save_settings(Settings(monitor_volume=1.4), path)
            self.assertEqual(load_settings(path).monitor_volume, 1.0)
            save_settings(Settings(monitor_volume=-0.2, monitor_output=-3), path)
            self.assertEqual(load_settings(path).monitor_volume, 0.0)
            self.assertEqual(load_settings(path).monitor_output, 0)

    def test_unknown_lowest_note_becomes_e2(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(json.dumps({"lowest_note": 41}), encoding="utf-8")
            self.assertEqual(load_settings(path).lowest_note, 40)


if __name__ == "__main__":
    unittest.main()
