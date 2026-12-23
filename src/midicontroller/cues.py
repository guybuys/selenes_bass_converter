import socket
import struct

# The test player listens here. One integer on /cue selects the picture.
CUE_HOST = "127.0.0.1"
CUE_PORT = 9000
CUE_QUIET = 1
CUE_KICK = 4
CUE_SNARE = 6


def visual_cue(forward: bool, kick_on: bool, snare_on: bool, idle: int) -> int:
    """Picture for the screen. A snare hit covers a kick until it falls quiet."""
    if not forward:
        return idle
    if snare_on:
        return CUE_SNARE
    if kick_on:
        return CUE_KICK
    return CUE_QUIET


def osc_int(address: str, value: int) -> bytes:
    """One OSC message with a single integer argument."""

    def padded(text: bytes) -> bytes:
        text += b"\0"
        while len(text) % 4:
            text += b"\0"
        return text

    return padded(address.encode("ascii")) + padded(b",i") + struct.pack(">i", int(value))


class CuePort:
    """Sends /cue to the local test player, and skips a repeat of the same number."""

    def __init__(self, host: str = CUE_HOST, port: int = CUE_PORT) -> None:
        self._host = host
        self._port = port
        self._last: int | None = None
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setblocking(False)

    @property
    def last(self) -> int | None:
        return self._last

    def offer(self, cue: int) -> None:
        cue = int(cue)
        if cue == self._last:
            return
        self._last = cue
        try:
            self._sock.sendto(osc_int("/cue", cue), (self._host, self._port))
        except OSError:
            return

    def close(self) -> None:
        self._sock.close()
