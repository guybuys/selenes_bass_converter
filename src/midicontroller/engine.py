from dataclasses import dataclass, replace
from threading import RLock

import numpy as np

from midicontroller.analyze import hop_brightness_db
from midicontroller.debug_log import DEBUG_SECONDS, DebugHop
from midicontroller.devices import InputDevice, find_device, list_input_devices
from midicontroller.gate import LevelMeasure, NoteGate
from midicontroller.midi_port import MidiPort
from midicontroller.notes import analysis_window, level_window
from midicontroller.pitch_watch import PitchWatch
from midicontroller.settings import Settings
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
        self._settings = settings or Settings()
        self._lock = RLock()
        self._pitch = None
        self._stream = None
        self._gate = NoteGate()
        self._level = self._make_level(self._settings)
        self._watch = PitchWatch()
        self._voice = PitchVoice()
        self._drums = DrumPulse()
        self._midi = MidiPort()
        self._hops = _HopBuffer(self._settings.hop_size)
        self._window = analysis_window(
            self._settings.lowest_note, self._settings.sample_rate, self._settings.hop_size
        )
        self._snapshot = Snapshot(window_size=self._window)
        self._debug_rows: list[DebugHop] = []
        self._debug_left = 0
        self._debug_total = 0
        self._debug_index = 0
        self._debug_on = False
        self._midi.open_port()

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

    def devices(self) -> list[InputDevice]:
        return list_input_devices()

    def snapshot(self) -> Snapshot:
        with self._lock:
            return self._snapshot

    def apply(self, settings: Settings) -> None:
        with self._lock:
            previous = self._settings
            running = self._stream is not None
            structural = (
                previous.device_name != settings.device_name
                or previous.input_channel != settings.input_channel
                or previous.lowest_note != settings.lowest_note
            )
            channel_changed = previous.midi_channel != settings.midi_channel
            retune = previous.octave != settings.octave or previous.bend_semitones != settings.bend_semitones
            test_changed = previous.test_mode != settings.test_mode
            if channel_changed or retune or test_changed:
                self._midi.send(self._voice.reset(), previous.midi_channel)
                self._midi.silence(previous.midi_channel)
            if test_changed or previous.end_drum != settings.end_drum:
                self._midi.send(self._drums.reset(), DRUM_CHANNEL)
                self._midi.silence(DRUM_CHANNEL)
            self._settings = settings
            self._window = analysis_window(settings.lowest_note, settings.sample_rate, settings.hop_size)
            if not running:
                self._snapshot = replace(self._snapshot, window_size=self._window, running=False)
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

        window = analysis_window(settings.lowest_note, settings.sample_rate, settings.hop_size)
        pitch = self._make_pitch(settings, window)
        stream = sd.InputStream(
            device=device.index,
            channels=device.channels,
            samplerate=settings.sample_rate,
            blocksize=settings.hop_size,
            dtype="float32",
            latency="low",
            callback=self._callback,
        )
        self.stop()
        with self._lock:
            self._settings = settings
            self._pitch = pitch
            self._window = window
            self._level = self._make_level(settings)
            self._hops = _HopBuffer(settings.hop_size)
            self._stream = stream
            self._snapshot = replace(
                self._snapshot, running=True, error=None, status="", window_size=window
            )
        try:
            stream.start()
        except Exception:
            with self._lock:
                self._pitch = None
                self._stream = None
                self._snapshot = replace(self._snapshot, running=False)
            stream.close()
            raise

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
        self._midi.close()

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

    def _callback(self, indata, frames, time_info, status) -> None:
        del frames, time_info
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
        if settings.test_mode:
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
