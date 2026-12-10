import threading

from midicontroller.notes import note_name

PORT_NAME = "bass2midi"
CLOCK_PORT_NAME = "bass2clock"
_OWN_PORTS = {PORT_NAME, CLOCK_PORT_NAME}


def describe_incoming(message) -> str | None:
    """One line for the MIDI monitor. Timing clocks are left out."""
    kind = getattr(message, "type", "")
    if kind in {"", "clock"}:
        return None
    channel = getattr(message, "channel", None)
    where = "" if channel is None else f" ch {int(channel) + 1}"
    if kind == "program_change":
        return f"PC {int(message.program) + 1}{where}"
    if kind == "control_change":
        return f"CC {int(message.control)} = {int(message.value)}{where}"
    if kind in {"note_on", "note_off"}:
        velocity = int(getattr(message, "velocity", 0))
        label = "note off" if kind == "note_off" or velocity == 0 else "note on"
        return f"{label} {note_name(int(message.note))}{where}"
    if kind in {"start", "stop", "continue"}:
        return kind
    if kind == "songpos":
        return f"song position {int(getattr(message, 'pos', 0))}"
    return kind


def is_panic(message) -> bool:
    """All Notes Off, All Sound Off, and Reset All Controllers."""
    return getattr(message, "type", "") == "control_change" and int(getattr(message, "control", -1)) in {120, 121, 123}


class MidiPort:
    def __init__(self) -> None:
        self.name = PORT_NAME
        self.error: str | None = None
        self._port = None
        self._send_lock = threading.Lock()

    @property
    def open(self) -> bool:
        return self._port is not None

    def open_port(self) -> None:
        if self._port is not None:
            return
        try:
            import mido

            mido.set_backend("mido.backends.rtmidi")
            self._port = mido.open_output(self.name, virtual=True)
            self.error = None
        except ImportError:
            self.error = "MIDI library missing. Install with: pip install -e ."
            self._port = None
        except Exception as exc:
            self.error = f"MIDI port did not open: {exc}"
            self._port = None

    def send(self, events: list, channel: int) -> None:
        port = self._port
        if port is None:
            return
        import mido

        wire = channel - 1
        for event in events:
            if event.kind == "note_on":
                message = mido.Message(
                    "note_on", note=event.note, velocity=event.velocity, channel=wire
                )
            elif event.kind == "note_off":
                message = mido.Message("note_off", note=event.note, velocity=0, channel=wire)
            elif event.kind == "pitchwheel":
                message = mido.Message("pitchwheel", pitch=event.pitch, channel=wire)
            else:
                continue
            with self._send_lock:
                port.send(message)

    def forward(self, message) -> None:
        port = self._port
        if port is None:
            return
        with self._send_lock:
            port.send(message)

    def silence(self, channel: int) -> None:
        port = self._port
        if port is None:
            return
        import mido

        wire = channel - 1
        with self._send_lock:
            port.send(mido.Message("control_change", channel=wire, control=123, value=0))
            port.send(mido.Message("pitchwheel", channel=wire, pitch=0))

    def close(self) -> None:
        with self._send_lock:
            port = self._port
            self._port = None
        if port is not None:
            port.close()


class MidiIn:
    """The pedalboard input. Messages arrive on a callback thread."""

    def __init__(self, on_message) -> None:
        self._on_message = on_message
        self._port = None
        self.name: str | None = None
        self.error: str | None = None

    def ports(self) -> list[str]:
        try:
            import mido

            mido.set_backend("mido.backends.rtmidi")
            return [name for name in mido.get_input_names() if name not in _OWN_PORTS]
        except Exception as exc:
            self.error = str(exc)
            return []

    def listen(self, name: str | None) -> None:
        if name == self.name and (self._port is not None or not name):
            return
        self.close()
        if not name:
            return
        try:
            import mido

            mido.set_backend("mido.backends.rtmidi")
            self._port = mido.open_input(name, callback=self._on_message)
            self.name = name
            self.error = None
        except Exception as exc:
            self.error = f"Pedal input did not open: {exc}"
            self.name = None

    def close(self) -> None:
        port = self._port
        self._port = None
        self.name = None
        if port is not None:
            port.close()


class ClockIn:
    """Virtual input MainStage can address when it sends MIDI clock."""

    def __init__(self, on_message) -> None:
        self.name = CLOCK_PORT_NAME
        self.error: str | None = None
        self._port = None
        self._on_message = on_message

    def open_port(self) -> None:
        if self._port is not None:
            return
        try:
            import mido

            mido.set_backend("mido.backends.rtmidi")
            self._port = mido.open_input(self.name, virtual=True, callback=self._on_message)
            self.error = None
        except Exception as exc:
            self.error = f"MIDI clock input did not open: {exc}"
            self._port = None

    def close(self) -> None:
        port = self._port
        self._port = None
        if port is not None:
            port.close()
