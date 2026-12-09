from dataclasses import dataclass, replace
from threading import RLock

import numpy as np

from midicontroller.analyze import hop_brightness_db
from midicontroller.debug_log import DEBUG_SECONDS, DebugHop
from midicontroller.devices import InputDevice, find_device, list_input_devices
from midicontroller.gate import LevelMeasure, NoteGate
from midicontroller.midi_port import MidiIn, MidiPort
from midicontroller.pedals import pedal_action
from midicontroller.monitor import Monitor
from midicontroller.notes import level_window, pitch_window
from midicontroller.pitch_watch import PitchWatch
from midicontroller.settings import Settings, resolve_mode
from midicontroller.voice import DRUM_CHANNEL, END_NOTES, KICK_NOTE, DrumPulse, PitchVoice
from midicontroller.yin import PitchEstimator


@dataclass(frozen=True)
class Snapshot:
    running: bool = False
    rms_db: float = -120.0
    peak: float = 0.0
    heard_midi: float = 0.0
    confidence: float = 0.0
    outgoing_note: int | None = None
    bend_cents: float = 0.0
    window_size: int = 2048
    gate_open: bool = False
    error: str | None = None
    status: str = ""


class _HopBuffer:
    def __init__(self, hop: int) -> None:
        self.hop = hop
        self._data = np.zeros(0, dtype=np.float32)

    def push(self, samples: np.ndarray) -> list[np.ndarray]:
        self._data = samples if self._data.size == 0 else np.concatenate((self._data, samples))
        blocks: list[np.ndarray] = []
        while self._data.size >= self.hop:
            blocks.append(self._data[: self.hop].copy())
            self._data = self._data[self.hop :].copy()
        return blocks


class Engine:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = resolve_mode(settings or Settings())
        self._lock = RLock()
        self._pitch = None
        self._stream = None
        self._gate = NoteGate()
        self._level = self._make_level(self._settings)
        self._watch = PitchWatch()
        self._voice = PitchVoice()
        self._drums = DrumPulse()
        self._monitor = Monitor(self._settings.monitor_volume)
        self._midi = MidiPort()
        self._pedals = MidiIn(self._on_pedal)
        self._last_program: int | None = None
        self._hops = _HopBuffer(self._settings.hop_size)
        self._window = pitch_window(
            self._settings.lowest_note,
            self._settings.sample_rate,
            self._settings.hop_size,
            self._settings.tuner,
        )
        self._snapshot = Snapshot(window_size=self._window)
        self._debug_rows: list[DebugHop] = []
        self._debug_left = 0
        self._debug_total = 0
        self._debug_index = 0
        self._debug_on = False
        self._midi.open_port()
        self._pedals.listen(self._settings.midi_input_name)

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def running(self) -> bool:
        return self._stream is not None

    @property
    def midi_error(self) -> str | None:
        return self._midi.error

    @property
    def port_name(self) -> str:
        return self._midi.name

    @property
    def last_program(self) -> int | None:
        return self._last_program

    @property
    def pedal_error(self) -> str | None:
        return self._pedals.error

    def midi_inputs(self) -> list[str]:
        return self._pedals.ports()

    def select_mode(self, mode: int) -> None:
        choice = mode if mode in (1, 2, 3) else 2
        with self._lock:
            current = self._settings
            if current.active_mode == choice:
                return
            self._release_note(current.midi_channel)
            self._voice.drop_repeats()
            self._settings = resolve_mode(replace(current, active_mode=choice))

    def devices(self) -> list[InputDevice]:
        return list_input_devices()

    def snapshot(self) -> Snapshot:
        with self._lock:
            return self._snapshot

    def apply(self, settings: Settings) -> None:
        settings = resolve_mode(settings)
        with self._lock:
            previous = self._settings
            running = self._stream is not None
            structural = (
                previous.device_name != settings.device_name
                or previous.input_channel != settings.input_channel
                or previous.monitor_output != settings.monitor_output
                or previous.lowest_note != settings.lowest_note
            )
            channel_changed = previous.midi_channel != settings.midi_channel
            mode_changed = previous.active_mode != settings.active_mode
            retune = previous.octave != settings.octave or previous.bend_semitones != settings.bend_semitones
            test_changed = previous.test_mode != settings.test_mode
            tuner_changed = previous.tuner != settings.tuner
            if channel_changed or mode_changed or retune or test_changed or tuner_changed:
                self._release_note(previous.midi_channel)
            if test_changed or previous.end_drum != settings.end_drum:
                self._midi.send(self._drums.reset(), DRUM_CHANNEL)
                self._midi.silence(DRUM_CHANNEL)
            pedal_input = previous.midi_input_name != settings.midi_input_name
            rule_changed = (
                previous.repeat_from != settings.repeat_from
                or previous.repeat_octave != settings.repeat_octave
            )
            self._settings = settings
            self._monitor.volume = settings.monitor_volume
            if mode_changed or rule_changed:
                self._voice.drop_repeats()
            self._window = pitch_window(
                settings.lowest_note, settings.sample_rate, settings.hop_size, settings.tuner
            )
            if running and self._pitch is not None and (
                tuner_changed or previous.lowest_note != settings.lowest_note
            ):
                self._pitch = self._make_pitch(settings, self._window)
            if not running:
                self._snapshot = replace(self._snapshot, window_size=self._window, running=False)
        if pedal_input:
            self._pedals.listen(settings.midi_input_name)
        if structural and running:
            self.start()

    def start(self) -> None:
        settings = self._settings
        device = find_device(list_input_devices(), settings.device_name)
        if device is None:
            raise RuntimeError("No audio input found")
        if settings.input_channel >= device.channels:
            raise RuntimeError("This input does not exist on the selected device")

        import sounddevice as sd

        window = pitch_window(
            settings.lowest_note, settings.sample_rate, settings.hop_size, settings.tuner
        )
        pitch = self._make_pitch(settings, window)
        monitor_problem = ""
        try:
            stream, outputs = self._build_stream(sd, device, settings, duplex=device.outputs > 0)
        except Exception:
            if device.outputs <= 0:
                raise
            stream, outputs = self._build_stream(sd, device, settings, duplex=False)
            monitor_problem = "Monitor output did not open. MIDI is still on."
        self.stop()
        with self._lock:
            self._settings = settings
            self._monitor.volume = settings.monitor_volume
            self._pitch = pitch
            self._window = window
            self._level = self._make_level(settings)
            self._hops = _HopBuffer(settings.hop_size)
            self._stream = stream
            self._snapshot = replace(
                self._snapshot,
                running=True,
                error=None,
                status=monitor_problem,
                window_size=window,
            )
        try:
            stream.start()
        except Exception as exc:
            self._drop_stream(stream)
            if outputs == 0:
                raise
            try:
                stream, _outputs = self._build_stream(sd, device, settings, duplex=False)
            except Exception:
                raise exc from None
            with self._lock:
                self._pitch = pitch
                self._stream = stream
                self._snapshot = replace(
                    self._snapshot,
                    running=True,
                    error=None,
                    status="Monitor output did not open. MIDI is still on.",
                    window_size=window,
                )
            try:
                stream.start()
            except Exception:
                self._drop_stream(stream)
                raise exc from None

    def _build_stream(self, sd, device, settings: Settings, duplex: bool):
        common = {
            "samplerate": settings.sample_rate,
            "blocksize": settings.hop_size,
            "dtype": "float32",
            "latency": "low",
        }
        if duplex and device.outputs > 0:
            chosen = min(max(0, settings.monitor_output), device.outputs - 1)
            outputs = chosen + 1
            stream = sd.Stream(
                device=(device.index, device.index),
                channels=(device.channels, outputs),
                callback=self._on_duplex,
                **common,
            )
            return stream, outputs
        stream = sd.InputStream(
            device=device.index,
            channels=device.channels,
            callback=self._on_input,
            **common,
        )
        return stream, 0

    def _drop_stream(self, stream) -> None:
        with self._lock:
            if self._stream is stream:
                self._stream = None
            self._pitch = None
            self._snapshot = replace(self._snapshot, running=False)
        stream.close()

    def _play(self, indata: np.ndarray, outdata: np.ndarray) -> None:
        """Copy the bass out before any pitch work, so monitoring stays one block behind."""
        if indata.ndim != 2 or indata.shape[1] <= self._settings.input_channel:
            outdata.fill(0)
            return
        mono = indata[:, self._settings.input_channel]
        channel = min(self._settings.monitor_output, outdata.shape[1] - 1)
        self._monitor.apply(mono, outdata, channel)

    def stop(self) -> None:
        with self._lock:
            stream = self._stream
            self._stream = None
            self._pitch = None
            channel = self._settings.midi_channel
            self._voice.drop_repeats()
            self._midi.send(self._voice.reset(), channel)
            self._midi.silence(channel)
            self._midi.send(self._drums.reset(), DRUM_CHANNEL)
            self._midi.silence(DRUM_CHANNEL)
            self._gate.reset()
            self._level.reset()
            self._watch.reset()
            self._snapshot = Snapshot(window_size=self._window, error=self._snapshot.error)
        if stream is not None:
            stream.stop()
            stream.close()

    def shutdown(self) -> None:
        self.stop()
        self._pedals.close()
        self._midi.close()

    def _on_pedal(self, message) -> None:
        if getattr(message, "type", "") == "program_change":
            shown = int(message.program) + 1
            self._last_program = shown
            settings = self._settings
            action = pedal_action(shown, (settings.mode1_pc, settings.mode2_pc, settings.mode3_pc))
            if action is not None:
                self.select_mode(action)
                return
        self._midi.forward(message)

    def _release_note(self, channel: int) -> None:
        self._midi.send(self._voice.reset(), channel)
        self._midi.silence(channel)

    def begin_debug(self) -> None:
        with self._lock:
            settings = self._settings
            total = int(DEBUG_SECONDS * settings.sample_rate / settings.hop_size)
            self._debug_rows = []
            self._debug_left = total
            self._debug_total = total
            self._debug_index = 0
            self._debug_on = True

    def debug_recording(self) -> bool:
        with self._lock:
            return self._debug_on

    def debug_counts(self) -> tuple[int, int]:
        with self._lock:
            return self._debug_index, self._debug_total

    def drain_debug(self) -> list[DebugHop]:
        with self._lock:
            rows = self._debug_rows
            self._debug_rows = []
            return rows

    def end_debug(self) -> list[DebugHop]:
        with self._lock:
            self._debug_on = False
            self._debug_left = 0
            rows = self._debug_rows
            self._debug_rows = []
            return rows

    def _capture_debug(
        self,
        settings: Settings,
        block: np.ndarray,
        rms_db: float,
        peak: float,
        detected: float,
        confidence: float,
        edges: list[str],
    ) -> None:
        if not self._debug_on or self._debug_left <= 0:
            return
        time_s = self._debug_index * settings.hop_size / settings.sample_rate
        self._debug_index += 1
        self._debug_left -= 1
        self._debug_rows.append(
            DebugHop(
                time_s=time_s,
                rms_db=rms_db,
                peak=peak,
                midi=detected if detected > 0 else 0.0,
                confidence=confidence,
                gate_open=self._gate.open,
                edge="+".join(edges),
                samples=np.asarray(block, dtype=np.float32).copy(),
            )
        )
        if self._debug_left == 0:
            self._debug_on = False

    def _make_pitch(self, settings: Settings, window: int) -> PitchEstimator:
        return PitchEstimator(window, settings.sample_rate)

    def _make_level(self, settings: Settings) -> LevelMeasure:
        window = level_window(settings.lowest_note, settings.sample_rate, settings.hop_size)
        return LevelMeasure(window)

    def _on_input(self, indata, frames, time_info, status) -> None:
        self._on_audio(indata, None, frames, time_info, status)

    def _on_duplex(self, indata, outdata, frames, time_info, status) -> None:
        try:
            self._play(indata, outdata)
        except Exception:
            outdata.fill(0)
        self._on_audio(indata, outdata, frames, time_info, status)

    def _on_audio(self, indata, outdata, frames, time_info, status) -> None:
        del outdata, frames, time_info
        try:
            with self._lock:
                settings = self._settings
                if self._pitch is None:
                    return
                if indata.shape[1] <= settings.input_channel:
                    self._snapshot = replace(
                        self._snapshot,
                        error="Input is outside the open device",
                    )
                    return
                samples = np.array(indata[:, settings.input_channel], dtype=np.float32, copy=True)
                blocks = self._hops.push(samples)
                overflow = str(status) if status else ""
                for block in blocks:
                    self._process_hop(block, settings, overflow)
        except Exception as exc:
            with self._lock:
                self._snapshot = replace(self._snapshot, error=str(exc))

    def _process_hop(self, block: np.ndarray, settings: Settings, overflow: str) -> None:
        peak = float(np.max(np.abs(block))) if block.size else 0.0
        rms_db = self._level.push(block)
        detected, confidence = self._pitch.push(block)
        edges = self._gate.feed(
            rms_db, settings.silence_db, settings.release_hops, settings.attack_db
        )
        extra = self._watch.feed(
            self._gate.open,
            detected,
            confidence,
            rms_db,
            level_onset="onset" in edges,
            settings=settings,
            bright_db=hop_brightness_db(block, settings.sample_rate),
        )
        if extra and "onset" not in edges:
            self._gate.acknowledge(rms_db)
        edges = edges + extra
        settle = max(3, self._window // settings.hop_size // 2)
        if settings.tuner:
            pitched = self._voice.update(False, detected, confidence, settings)
            self._midi.send(pitched, settings.midi_channel)
            self._midi.send(self._drums.reset(), DRUM_CHANNEL)
        elif settings.test_mode:
            pitched = self._voice.update(False, detected, confidence, settings)
            drums = []
            for edge in edges:
                drum = KICK_NOTE if edge == "onset" else END_NOTES.get(settings.end_drum, 38)
                drums.extend(self._drums.trigger(drum, settings.velocity))
            drums.extend(self._drums.tick())
            self._midi.send(pitched, settings.midi_channel)
            self._midi.send(drums, DRUM_CHANNEL)
        else:
            new_onset = "onset" in edges and self._voice.note is not None
            pitched = self._voice.update(
                self._gate.open,
                detected,
                confidence,
                settings,
                new_onset=new_onset,
                settle_hops=settle,
            )
            self._midi.send(pitched, settings.midi_channel)
        self._snapshot = Snapshot(
            running=True,
            rms_db=rms_db,
            peak=peak,
            heard_midi=detected if detected > 0 else 0.0,
            confidence=confidence,
            outgoing_note=self._voice.note,
            bend_cents=self._voice.bend_cents,
            window_size=self._window,
            gate_open=self._gate.open,
            error=None,
            status=overflow,
        )
        self._capture_debug(settings, block, rms_db, peak, detected, confidence, edges)
