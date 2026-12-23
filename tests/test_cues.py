import socket
import unittest

import numpy as np

from midicontroller.cues import CUE_KICK, CUE_QUIET, CUE_SNARE, CuePort, osc_int, visual_cue
from midicontroller.drum_trigger import HOLD_HOPS
from midicontroller.engine import Engine
from midicontroller.settings import Settings


class VisualCueTests(unittest.TestCase):
    def test_forward_off_uses_the_idle_cue(self) -> None:
        self.assertEqual(visual_cue(False, True, True, 3), 3)

    def test_a_kick_then_a_snare_then_quiet(self) -> None:
        self.assertEqual(visual_cue(True, True, False, 2), CUE_KICK)
        self.assertEqual(visual_cue(True, True, True, 2), CUE_SNARE)
        self.assertEqual(visual_cue(True, False, False, 2), CUE_QUIET)

    def test_the_packet_is_an_integer_cue(self) -> None:
        self.assertEqual(osc_int("/cue", 3), osc_int("/cue", 3))
        self.assertIn(b"/cue", osc_int("/cue", 6))
        self.assertTrue(osc_int("/cue", 4).endswith(b"\x00\x00\x00\x04"))


class EngineCueTests(unittest.TestCase):
    def test_parts_and_hits_choose_the_cue(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.5)
        engine = Engine(Settings(sends_drums=True, sends_midi=False, active_mode=1, idle_cue=3))
        engine._cues.close()
        engine._cues = CuePort("127.0.0.1", sock.getsockname()[1])
        engine._pitch = type("Pitch", (), {"push": lambda _self, _block: (0.0, 0.0)})()
        quiet = np.zeros(256, dtype=np.float32)
        hit = np.full(256, 0.8, dtype=np.float32)
        try:
            engine._process_hop(quiet, engine.settings, "")
            self.assertEqual(self._cue(sock), 3)
            engine._settings = Settings(
                sends_drums=True,
                sends_midi=False,
                active_mode=1,
                mode1_drums=True,
                drums_forward=True,
                idle_cue=3,
            )
            engine._process_hop(quiet, engine.settings, "")
            self.assertEqual(self._cue(sock), 1)
            engine._process_hop(quiet, engine.settings, "", kick=hit, snare=quiet)
            self.assertEqual(self._cue(sock), 4)
            engine._process_hop(quiet, engine.settings, "", kick=hit, snare=hit)
            self.assertEqual(self._cue(sock), 6)
            for _ in range(HOLD_HOPS):
                engine._process_hop(quiet, engine.settings, "", kick=quiet, snare=quiet)
            self.assertEqual(self._cue(sock), 1)
            engine._settings = Settings(
                sends_drums=True, sends_midi=False, active_mode=1, drums_forward=False, idle_cue=2
            )
            engine._process_hop(quiet, engine.settings, "")
            self.assertEqual(self._cue(sock), 2)
        finally:
            engine.shutdown()
            sock.close()

    def _cue(self, sock: socket.socket) -> int:
        packet, _addr = sock.recvfrom(256)
        self.assertTrue(packet.startswith(b"/cue\0"))
        return int.from_bytes(packet[-4:], "big")


if __name__ == "__main__":
    unittest.main()
