import tempfile
import unittest
from pathlib import Path

import numpy as np

from midicontroller.analyze import analyze_samples, high_band_db
from midicontroller.debug_log import recount_gate
from midicontroller.settings import Settings
from midicontroller.wav_file import read_wav, write_wav


class WavAndAnalyzeTests(unittest.TestCase):
    def test_a_bright_click_raises_the_high_band(self) -> None:
        rate = 48000
        hop = 256
        time = np.arange(rate) / rate
        audio = (0.2 * np.sin(2 * np.pi * 82.41 * time)).astype(np.float32)
        start = 80 * hop
        audio[start : start + hop] += (0.4 * np.sin(2 * np.pi * 4000 * time[:hop])).astype(np.float32)
        band = high_band_db(audio, rate, hop)
        self.assertEqual(len(band), len(audio) // hop)
        self.assertGreater(band[80], band[60] + 10)
    def test_wav_roundtrip_keeps_the_tone(self) -> None:
        rate = 48000
        time = np.arange(rate) / rate
        tone = (0.25 * np.sin(2 * np.pi * 82.41 * time)).astype(np.float32)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tone.wav"
            write_wav(path, tone, rate)
            loaded, loaded_rate = read_wav(path)
        self.assertEqual(loaded_rate, rate)
        self.assertEqual(loaded.size, tone.size)
        self.assertLess(float(np.max(np.abs(loaded - tone))), 1 / 32767 + 1e-6)

    def test_a_pulsed_low_note_starts_once(self) -> None:
        rate = 48000
        period = int(round(rate / 87.31))
        audio = np.zeros(rate, dtype=np.float32)
        pulse = np.hanning(64).astype(np.float32) * 0.45
        for start in range(int(0.15 * rate), int(0.75 * rate), period):
            audio[start : start + pulse.size] += pulse
        hops = analyze_samples(audio, rate, Settings(silence_db=-40, attack_db=6, lowest_note=33))
        self.assertEqual([hop.edge for hop in hops if hop.edge], ["onset", "offset"])

    def test_a_steady_note_between_rests_is_one_onset_and_one_end(self) -> None:
        rate = 48000
        time = np.arange(rate) / rate
        audio = np.zeros(rate, dtype=np.float32)
        tone = 0.25 * np.sin(2 * np.pi * 82.41 * time)
        audio[int(0.2 * rate) : int(0.7 * rate)] = tone[int(0.2 * rate) : int(0.7 * rate)]
        hops = analyze_samples(audio, rate, Settings(silence_db=-40, attack_db=6, lowest_note=40))
        self.assertEqual([hop.edge for hop in hops if hop.edge], ["onset", "offset"])

    def test_recount_uses_the_new_attack_threshold(self) -> None:
        from midicontroller.debug_log import DebugHop

        hops = []
        for index, level in enumerate([-70] * 4 + [-20] * 10 + [-32] * 20 + [-8] * 10):
            hops.append(
                DebugHop(
                    time_s=index * 256 / 48000,
                    rms_db=level,
                    peak=0.1,
                    midi=40,
                    confidence=0.9,
                    gate_open=False,
                    edge="",
                )
            )
        wide = recount_gate(hops, silence_db=-50, attack_db=6, release_hops=8)
        strict = recount_gate(hops, silence_db=-50, attack_db=30, release_hops=8)
        self.assertEqual(sum("onset" in hop.edge for hop in wide), 2)
        self.assertEqual(sum("onset" in hop.edge for hop in strict), 1)
