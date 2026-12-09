import unittest

import numpy as np

from midicontroller.engine import Engine
from midicontroller.monitor import Monitor
from midicontroller.settings import Settings


class MonitorTests(unittest.TestCase):
    def test_silence_writes_nothing(self) -> None:
        out = np.ones((4, 2), dtype=np.float32)
        Monitor(0.0).apply(np.array([0.5, -0.5, 0.25, 1.0], dtype=np.float32), out)
        self.assertTrue(np.all(out == 0.0))

    def test_volume_goes_only_to_the_chosen_output(self) -> None:
        mono = np.array([0.2, -0.4, 0.8], dtype=np.float32)
        out = np.ones((3, 4), dtype=np.float32)
        Monitor(0.5).apply(mono, out, channel=2)
        np.testing.assert_allclose(out[:, 2], mono * 0.5)
        for column in (0, 1, 3):
            self.assertTrue(np.all(out[:, column] == 0.0))

    def test_volume_does_not_pass_unity(self) -> None:
        monitor = Monitor(3.0)
        self.assertEqual(monitor.volume, 1.0)
        monitor.volume = -1.0
        self.assertEqual(monitor.volume, 0.0)

    def test_the_engine_keeps_the_level_without_opening_audio(self) -> None:
        engine = Engine(Settings(monitor_volume=0.25, input_channel=1))
        try:
            played = np.ones((4, 2), dtype=np.float32)
            incoming = np.zeros((4, 3), dtype=np.float32)
            incoming[:, 1] = [0.2, -0.4, 0.6, 1.0]
            engine._play(incoming, played)
            np.testing.assert_allclose(played[:, 0], incoming[:, 1] * 0.25)
            self.assertTrue(np.all(played[:, 1] == 0.0))
            engine.apply(Settings(monitor_volume=0.5, input_channel=1, monitor_output=1))
            self.assertEqual(engine.settings.monitor_output, 1)
            self.assertFalse(engine.running)
            engine._play(incoming, played)
            np.testing.assert_allclose(played[:, 1], incoming[:, 1] * 0.5)
            self.assertTrue(np.all(played[:, 0] == 0.0))
        finally:
            engine.shutdown()


if __name__ == "__main__":
    unittest.main()
