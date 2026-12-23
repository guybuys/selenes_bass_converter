import csv
import time
from collections import deque
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from threading import RLock

import numpy as np

from midicontroller.analyze import hop_brightness_db
from midicontroller.debug_log import DEBUG_SECONDS, DebugHop
from midicontroller.drum_trigger import DrumTrigger, peak_db
from midicontroller.devices import InputDevice, find_device, list_input_devices
from midicontroller.gate import LevelMeasure, NoteGate
from midicontroller.clock import ClockView, MidiClock
from midicontroller.cues import CuePort, visual_cue
from midicontroller.midi_port import ClockIn, MidiIn, MidiPort, describe_incoming, is_panic
from midicontroller.pedals import pedal_action
from midicontroller.quantize import Quantizer, grid_crossed, grid_ticks
from midicontroller.monitor import Monitor
from midicontroller.notes import level_window, note_name, pitch_window, quantize_midi
from midicontroller.pitch_watch import PitchWatch
from midicontroller.sequence import Sequencer, pattern_of
from midicontroller.settings import Settings, resolve_mode
from midicontroller.tracker import MidiEvent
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
    kick_lamp: str = "off"
    snare_lamp: str = "off"
    kick_meter: float = -120.0
    snare_meter: float = -120.0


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
        self._kick = DrumTrigger()
        self._snare = DrumTrigger()
        self._kick_meter = (-120.0, 0.0)
        self._snare_meter = (-120.0, 0.0)
        self._preview: dict[str, tuple[int, float]] = {}
        self._monitor = Monitor(self._settings.monitor_volume)
        self._midi = MidiPort()
        self._pedals = MidiIn(self._on_pedal)
        self._clock = MidiClock()
        self._clock_in = ClockIn(self._on_clock)
        self._quantizer = Quantizer()
        self._sequence = Sequencer()
        self._cues = CuePort()
        self._midi_monitor = False
        self._midi_log: deque[str] = deque(maxlen=200)
        self._midi_file = None
        self._midi_writer: csv.writer | None = None
        self._last_program: int | None = None
        self._patch_program: int | None = None
        self._hops = _HopBuffer(self._settings.hop_size)
        self._kick_hops = _HopBuffer(self._settings.hop_size)
        self._snare_hops = _HopBuffer(self._settings.hop_size)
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
        self._clock_in.open_port()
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

    @property
    def patch_program(self) -> int | None:
        return self._patch_program

    def release_notes(self) -> None:
        with self._lock:
            self._release_note(self._settings.midi_channel)

    def clock_view(self) -> ClockView:
        view = self._clock.view(time.monotonic())
        if self._clock_in.error and view.bpm is None and not view.running:
            return replace(view, error=self._clock_in.error)
        return view

    def select_mode(self, mode: int) -> None:
        choice = mode if mode in (1, 2, 3) else 2
        with self._lock:
            current = self._settings
            self._release_note(current.midi_channel)
            self._voice.drop_repeats()
            if current.active_mode == choice:
                return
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
            released = self._sequence.use(
                pattern_of(settings.sequence) if settings.sequence_on else ()
            )
            if released:
                self._midi.send(released, previous.midi_channel)
            if test_changed or previous.end_drum != settings.end_drum:
                self._midi.send(self._drums.reset(), DRUM_CHANNEL)
                self._midi.silence(DRUM_CHANNEL)
            if (
                previous.sends_drums != settings.sends_drums
                or previous.drums_forward != settings.drums_forward
                or previous.kick_note != settings.kick_note
                or previous.snare_note != settings.snare_note
                or mode_changed
            ):
                self._midi.send(self._kick.reset() + self._snare.reset(), DRUM_CHANNEL)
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
            self._midi.send(self._kick.reset() + self._snare.reset(), DRUM_CHANNEL)
            self._preview.clear()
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
        self._clock_in.close()
        self._midi.close()
        with self._lock:
            self._close_midi_file()
            self._cues.close()

    def set_midi_monitor(self, enabled: bool, path: Path | None = None) -> None:
        with self._lock:
            self._midi_monitor = enabled
            self._close_midi_file()
            if not enabled:
                self._midi_log.clear()
                return
            if path is None:
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            self._midi_file = path.open("w", encoding="utf-8", newline="")
            self._midi_writer = csv.writer(self._midi_file)
            self._midi_writer.writerow(["time", "source", "message"])
            self._midi_file.flush()

    def _close_midi_file(self) -> None:
        handle = self._midi_file
        self._midi_file = None
        self._midi_writer = None
        if handle is not None:
            handle.close()

    def midi_log(self) -> list[str]:
        with self._lock:
            return list(self._midi_log)

    def _log_midi(self, source: str, message) -> None:
        if not self._midi_monitor:
            return
        text = describe_incoming(message)
        if text is None:
            return
        with self._lock:
            self._midi_log.append(f"{source}  {text}")
            if self._midi_writer is not None and self._midi_file is not None:
                self._midi_writer.writerow(
                    [datetime.now().strftime("%H:%M:%S.%f")[:-3], source, text]
                )
                self._midi_file.flush()

    def _release_held(self, channel: int) -> None:
        events = self._sequence.reset() + self._voice.reset()
        pairs = self._quantizer.release()
        if not events and not pairs:
            return
        for event, wire in pairs:
            self._midi.send([event], wire)
        self._midi.send(events, channel)
        self._midi.silence(channel)

    def _on_clock(self, message) -> None:
        self._log_midi("clock", message)
        kind = getattr(message, "type", "")
        if is_panic(message):
            with self._lock:
                self._release_held(self._settings.midi_channel)
            return
        if kind == "program_change":
            shown = int(message.program) + 1
            settings = self._settings
            # MainStage sends the pedal program back out on this port. Those
            # numbers switch a part and leave the song as it is.
            if pedal_action(shown, (settings.mode1_pc, settings.mode2_pc, settings.mode3_pc)) is not None:
                return
            self._patch_program = shown
            return
        if kind not in {"clock", "start", "stop", "continue", "songpos"}:
            return
        moved = self._clock.receive(kind, time.monotonic(), getattr(message, "pos", None))
        with self._lock:
            if kind == "stop":
                self._release_held(self._settings.midi_channel)
                return
            if moved is None:
                return
            previous, ticks = moved
            grid = grid_ticks(self._settings.quantize)
            view = self._clock.view(time.monotonic())
            if grid > 0 and view.running and grid_crossed(previous, ticks, grid):
                if self._settings.sequence_on:
                    self._sequence.use(pattern_of(self._settings.sequence))
                    self._midi.send(
                        self._sequence.step(self._settings.velocity, grid, ticks),
                        self._settings.midi_channel,
                    )
                    live = self._sequence.take_live()
                    if live is not None:
                        self._voice.note = live
                        self._send_pitched(
                            [MidiEvent("note_on", note=live, velocity=self._settings.velocity)],
                            self._settings.midi_channel,
                        )
                line = ticks - (ticks % grid)
                for event, channel in self._quantizer.boundary(line, grid):
                    self._midi.send([event], channel)

    def _on_pedal(self, message) -> None:
        self._log_midi("pedal", message)
        if is_panic(message):
            with self._lock:
                self._release_held(self._settings.midi_channel)
            self._midi.forward(message)
            return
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
        for event, wire in self._quantizer.release():
            self._midi.send([event], wire)
        events = self._voice.reset() + self._sequence.reset()
        self._midi.send(events, channel)
        self._midi.silence(channel)

    def sequence_steps(self) -> tuple[tuple[str, ...], int | None]:
        """Note names for the active part, and the step that is lit."""
        with self._lock:
            if not self._settings.sequence_on or not self._sequence.pattern:
                return (), None
            names = tuple(note_name(note) for note in self._sequence.pattern)
            return names, self._sequence.lit_index

    def sequence_status(self) -> str:
        with self._lock:
            if not self._settings.sequence_on or not pattern_of(self._settings.sequence):
                return ""
            view = self._clock.view(time.monotonic())
            if not view.running:
                return "Sequence on · waiting for the clock"
            return self._sequence.status() or "Sequence waiting"

    def _route_pitched(self, pitched: list, settings: Settings, held: int | None = None) -> None:
        view = self._clock.view(time.monotonic())
        if settings.sequence_on and view.running and not view.fresh:
            self._release_held(settings.midi_channel)
            self._send_pitched(pitched, settings.midi_channel)
            return
        pattern = pattern_of(settings.sequence) if settings.sequence_on and view.running else ()
        if not pattern:
            released = self._sequence.use(())
            if released:
                self._midi.send(released, settings.midi_channel)
            self._send_pitched(pitched, settings.midi_channel)
            return
        self._sequence.use(pattern)
        live = []
        for event in pitched:
            if event.kind == "note_on" and self._sequence.hear(event.note):
                continue
            if event.kind == "note_on":
                live.extend(self._sequence.reset())
                live.append(event)
            elif not self._sequence.running and not self._sequence.armed:
                live.append(event)
        immediate = [event for event in live if event.kind == "note_off"]
        queued = [event for event in live if event.kind != "note_off"]
        if immediate:
            self._midi.send(immediate, settings.midi_channel)
        if queued:
            self._send_pitched(queued, settings.midi_channel)
        tick, clock_on = self._clock.position()
        grid = grid_ticks(settings.quantize) if clock_on else 0
        released, live = self._sequence.hold(held, tick if clock_on else None, grid)
        if released:
            self._midi.send(released, settings.midi_channel)
        if live is not None:
            self._voice.note = live
            self._send_pitched(
                [MidiEvent("note_on", note=live, velocity=settings.velocity)],
                settings.midi_channel,
            )

    def _send_pitched(self, events: list, channel: int) -> None:
        view = self._clock.view(time.monotonic())
        grid = grid_ticks(self._settings.quantize) if view.running and view.fresh else 0
        for event, wire in self._quantizer.take(events, channel, grid):
            self._midi.send([event], wire)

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
        clock_tick, clock_running = self._clock.position()
        self._debug_rows.append(
            DebugHop(
                time_s=time_s,
                rms_db=rms_db,
                peak=peak,
                midi=detected if detected > 0 else 0.0,
                confidence=confidence,
                gate_open=self._gate.open,
                edge="+".join(edges),
                clock_tick=clock_tick,
                clock_running=clock_running,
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
                kick_blocks = self._side_blocks(self._kick_hops, indata, settings.kick_channel)
                snare_blocks = self._side_blocks(self._snare_hops, indata, settings.snare_channel)
                overflow = str(status) if status else ""
                for index, block in enumerate(blocks):
                    kick = kick_blocks[index] if index < len(kick_blocks) else None
                    snare = snare_blocks[index] if index < len(snare_blocks) else None
                    self._process_hop(block, settings, overflow, kick, snare)
        except Exception as exc:
            with self._lock:
                self._snapshot = replace(self._snapshot, error=str(exc))

    def _side_blocks(self, hops: _HopBuffer, indata, channel: int) -> list[np.ndarray]:
        if indata.ndim != 2 or channel < 0 or channel >= indata.shape[1]:
            return []
        column = np.array(indata[:, channel], dtype=np.float32, copy=True)
        return hops.push(column)

    def _meter(self, previous: tuple[float, float], db: float) -> tuple[float, float]:
        """Keep a short peak so the settings meter can catch a hit between refreshes."""
        held, until = previous
        now = time.monotonic()
        if db >= held or now >= until:
            return db, now + 0.35
        return previous

    def _block_db(self, block: np.ndarray | None) -> float:
        if block is None or block.size == 0:
            return -120.0
        return peak_db(float(np.max(np.abs(block))))

    def preview_drum(self, which: str) -> None:
        """Send the song's kick or snare once, at the same velocity as a real hit."""
        with self._lock:
            settings = self._settings
            note = settings.kick_note if which == "kick" else settings.snare_note
            self._end_preview(which)
            self._midi.send(
                [MidiEvent("note_on", note=note, velocity=settings.velocity)],
                DRUM_CHANNEL,
            )
            self._preview[which] = (note, time.monotonic() + 0.12)

    def poll_previews(self) -> None:
        with self._lock:
            now = time.monotonic()
            finished = [which for which, (_note, until) in self._preview.items() if now >= until]
            for which in finished:
                self._end_preview(which)

    def _end_preview(self, which: str) -> None:
        pending = self._preview.pop(which, None)
        if pending is None:
            return
        note, _until = pending
        trigger = self._kick if which == "kick" else self._snare
        if trigger.note == note:
            return
        self._midi.send([MidiEvent("note_off", note=note)], DRUM_CHANNEL)

    def _one_drum(self, trigger: DrumTrigger, block: np.ndarray | None, threshold: float, forward: bool, note: int) -> str:
        if block is None or block.size == 0:
            return trigger.lamp()
        peak = float(np.max(np.abs(block)))
        self._midi.send(trigger.feed(peak, threshold, forward, note, self._settings.velocity), DRUM_CHANNEL)
        return trigger.lamp()

    def _trigger_drums(self, kick: np.ndarray | None, snare: np.ndarray | None, settings: Settings) -> tuple[str, str]:
        if not settings.sends_drums or settings.tuner or settings.test_mode:
            if self._kick.lamp() != "off" or self._snare.lamp() != "off":
                self._midi.send(self._kick.reset() + self._snare.reset(), DRUM_CHANNEL)
            return "off", "off"
        return (
            self._one_drum(self._kick, kick, settings.kick_db, settings.drums_forward, settings.kick_note),
            self._one_drum(self._snare, snare, settings.snare_db, settings.drums_forward, settings.snare_note),
        )

    def _process_hop(
        self,
        block: np.ndarray,
        settings: Settings,
        overflow: str,
        kick: np.ndarray | None = None,
        snare: np.ndarray | None = None,
    ) -> None:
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
        elif not settings.sends_midi:
            pitched = self._voice.update(False, detected, confidence, settings)
            self._midi.send(pitched, settings.midi_channel)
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
            held = None
            if (
                self._gate.open
                and detected > 0
                and confidence >= settings.confidence
                and detected >= settings.lowest_note - 0.5
            ):
                held = quantize_midi(detected)
            self._route_pitched(pitched, settings, held)
        sounding = self._sequence.sounding
        self._kick_meter = self._meter(self._kick_meter, self._block_db(kick))
        self._snare_meter = self._meter(self._snare_meter, self._block_db(snare))
        kick_lamp, snare_lamp = self._trigger_drums(kick, snare, settings)
        forward = settings.sends_drums and settings.drums_forward and not settings.tuner and not settings.test_mode
        self._cues.offer(
            visual_cue(forward, kick_lamp != "off", snare_lamp != "off", settings.idle_cue)
        )
        self._snapshot = Snapshot(
            running=True,
            rms_db=rms_db,
            peak=peak,
            heard_midi=detected if detected > 0 else 0.0,
            confidence=confidence,
            outgoing_note=sounding if sounding is not None else self._voice.note,
            bend_cents=self._voice.bend_cents,
            window_size=self._window,
            gate_open=self._gate.open,
            error=None,
            status=overflow,
            kick_lamp=kick_lamp,
            snare_lamp=snare_lamp,
            kick_meter=self._kick_meter[0],
            snare_meter=self._snare_meter[0],
        )
        self._capture_debug(settings, block, rms_db, peak, detected, confidence, edges)
