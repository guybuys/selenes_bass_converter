PORT_NAME = "MidiController Out"


class MidiPort:
    def __init__(self) -> None:
        self.name = PORT_NAME
        self.error: str | None = None
        self._port = None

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
            port.send(message)

    def silence(self, channel: int) -> None:
        port = self._port
        if port is None:
            return
        import mido

        wire = channel - 1
        port.send(mido.Message("control_change", channel=wire, control=123, value=0))
        port.send(mido.Message("pitchwheel", channel=wire, pitch=0))

    def close(self) -> None:
        port = self._port
        self._port = None
        if port is not None:
            port.close()
