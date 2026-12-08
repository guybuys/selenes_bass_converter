import sys
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from midicontroller.analyze import analyze_samples, high_band_db
from midicontroller.debug_log import (
    TakeWriter,
    format_report,
    load_take,
    meta_from_settings,
    new_take_path,
    recount_gate,
    summary_line,
    take_directory,
)
from midicontroller.wav_file import PcmBuffer, read_wav, write_wav
from midicontroller.engine import Engine
from midicontroller.notes import analysis_window, latency_ms, midi_to_hz, note_name
from midicontroller.settings import LOWEST_NOTE_CHOICES, Settings, load_settings, save_settings
from midicontroller.ui.meter import LevelMeter
from midicontroller.ui.take_plot import TakePlot


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("MidiController")
    window = MainWindow()
    window.show()
    return app.exec()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MidiController")
        self.resize(860, 820)
        self._saved = load_settings()
        self.engine = Engine(self._saved)
        self._devices = []
        self._device_touched = False
        self._clip_until = 0.0
        self._writer: TakeWriter | None = None
        self._pcm: PcmBuffer | None = None
        self._file_samples = None
        self._file_rate = 48000
        self._file_hops = None
        self._file_path = None
        self._build()
        self._load_widgets(self._saved)
        self.engine.apply(self._collect())
        self._timer = self.startTimer(33)
        self._refresh()

    def _build(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)
        layout.addWidget(self._settings_box(), 0)
        layout.addWidget(self._readout_box(), 1)

    def _settings_box(self) -> QWidget:
        panel = QWidget()
        panel.setMinimumWidth(320)
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)

        audio = QGroupBox("Audio")
        audio_form = QFormLayout(audio)
        self.device_combo = QComboBox()
        self.device_combo.currentIndexChanged.connect(self._device_changed)
        self.channel_combo = QComboBox()
        self.channel_combo.currentIndexChanged.connect(self._setting_changed)
        refresh = QPushButton("Refresh devices")
        refresh.clicked.connect(self._reload_devices)
        audio_form.addRow("Device", self.device_combo)
        audio_form.addRow("Input", self.channel_combo)
        audio_form.addRow(refresh)

        measure = QGroupBox("Pitch")
        measure_form = QFormLayout(measure)
        self.lowest = QComboBox()
        for note, label in LOWEST_NOTE_CHOICES:
            self.lowest.addItem(label, note)
        self.lowest.setToolTip(
            "Lowest note you play. This sets the analysis window, and therefore the latency."
        )
        self.lowest.currentIndexChanged.connect(self._setting_changed)
        self.silence = QDoubleSpinBox()
        self.silence.setRange(-90.0, -20.0)
        self.silence.setSingleStep(1.0)
        self.silence.setSuffix(" dB")
        self.silence.valueChanged.connect(self._setting_changed)
        self.attack = QDoubleSpinBox()
        self.attack.setRange(3.0, 18.0)
        self.attack.setSingleStep(0.5)
        self.attack.setDecimals(1)
        self.attack.setSuffix(" dB")
        self.attack.setToolTip(
            "How much louder a new pluck must be than the note already sounding. "
            "Lower catches softer eighth notes. Higher ignores a bump while a note decays."
        )
        self.attack.valueChanged.connect(self._setting_changed)
        self.confidence = QDoubleSpinBox()
        self.confidence.setRange(0.05, 0.99)
        self.confidence.setSingleStep(0.05)
        self.confidence.setDecimals(2)
        self.confidence.valueChanged.connect(self._setting_changed)
        measure_form.addRow("Lowest note", self.lowest)
        measure_form.addRow("Silence", self.silence)
        measure_form.addRow("Attack", self.attack)
        measure_form.addRow("Confidence", self.confidence)
        self.window_label = QLabel("")
        self.window_label.setWordWrap(True)
        measure_form.addRow(self.window_label)

        midi = QGroupBox("MIDI")
        midi_form = QFormLayout(midi)
        self.octave = QSpinBox()
        self.octave.setRange(-2, 2)
        self.octave.setToolTip("Shifts the outgoing note. Does not make tracking faster.")
        self.octave.valueChanged.connect(self._setting_changed)
        self.octave_hint = QLabel("")
        octave_row = QWidget()
        octave_layout = QHBoxLayout(octave_row)
        octave_layout.setContentsMargins(0, 0, 0, 0)
        octave_layout.addWidget(self.octave)
        octave_layout.addWidget(self.octave_hint)
        self.pitch_bend = QCheckBox("Pitch bend")
        self.pitch_bend.setToolTip(
            "While a note is held, send pitch bend. Off sends note on and note off only."
        )
        self.pitch_bend.toggled.connect(self._setting_changed)
        self.bend = QSpinBox()
        self.bend.setRange(1, 12)
        self.bend.setSuffix(" semitones")
        self.bend.setToolTip("Set the synth pitch bend range to the same value.")
        self.bend.valueChanged.connect(self._setting_changed)
        self.midi_channel = QSpinBox()
        self.midi_channel.setRange(1, 16)
        self.midi_channel.valueChanged.connect(self._setting_changed)
        self.test_mode = QCheckBox("Gate test")
        self.test_mode.setToolTip(
            "Channel 10. A kick for every pluck, including the next eighth note. "
            "Snare or hi-hat only when the line ends in a rest. Pitched notes stay off."
        )
        self.test_mode.toggled.connect(self._setting_changed)
        self.end_drum = QComboBox()
        self.end_drum.addItem("Snare", "snare")
        self.end_drum.addItem("Hi-hat", "hat")
        self.end_drum.setToolTip("Drum for the end of the note, including a mute into a rest.")
        self.end_drum.currentIndexChanged.connect(self._setting_changed)
        self.repeat_octave = QCheckBox("Repeat octave")
        self.repeat_octave.setToolTip(
            "From the third fast repeat of the same note, alternate one octave higher. "
            "Two repeats stay as played."
        )
        self.repeat_octave.toggled.connect(self._setting_changed)
        midi_form.addRow("Octave", octave_row)
        midi_form.addRow(self.repeat_octave)
        midi_form.addRow(self.pitch_bend)
        midi_form.addRow("Bend range", self.bend)
        midi_form.addRow("Channel", self.midi_channel)
        midi_form.addRow(self.test_mode)
        midi_form.addRow("End drum", self.end_drum)

        self.start_button = QPushButton("Start")
        self.start_button.clicked.connect(self._toggle)
        self.record_button = QPushButton("Record debug")
        self.record_button.setToolTip(
            "Save 40 seconds of the bass as WAV, plus the measurements. "
            "Double-click the WAV to hear it. Open it here to try other thresholds."
        )
        self.record_button.clicked.connect(self._toggle_record)
        self.open_button = QPushButton("Open recording")
        self.open_button.clicked.connect(self._open_recording)
        self.analyze_button = QPushButton("Analyze again")
        self.analyze_button.setEnabled(False)
        self.analyze_button.setToolTip(
            "Run the open file again with the silence, attack and lowest note now on screen."
        )
        self.analyze_button.clicked.connect(self._analyze_open_file)
        self.record_label = QLabel("Saves 40 seconds of audio and measurements.")
        self.record_label.setWordWrap(True)

        outer.addWidget(audio)
        outer.addWidget(measure)
        outer.addWidget(midi)
        outer.addWidget(self.start_button)
        outer.addWidget(self.record_button)
        outer.addWidget(self.open_button)
        outer.addWidget(self.analyze_button)
        outer.addWidget(self.record_label)
        outer.addStretch(1)
        return panel

    def _readout_box(self) -> QWidget:
        box = QGroupBox("Signal")
        layout = QVBoxLayout(box)
        self.meter = LevelMeter()
        self.level_label = QLabel("— dB")
        self.level_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.note_label = QLabel("—")
        self.note_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = QFont("Menlo", 64)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.note_label.setFont(font)
        self.detail_label = QLabel("Stopped")
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setWordWrap(True)
        layout.addWidget(self.meter)
        layout.addWidget(self.level_label)
        layout.addStretch(1)
        layout.addWidget(self.note_label)
        layout.addWidget(self.detail_label)
        self.plot = TakePlot()
        self.plot_label = QLabel(
            "Scroll to zoom, drag to move, double-click to fit. "
            "Green is level, blue is brightness above 1 kHz, the pale line is pitch. "
            "Yellow starts a note."
        )
        self.plot_label.setWordWrap(True)
        layout.addWidget(self.plot)
        layout.addWidget(self.plot_label)
        layout.addStretch(1)
        return box

    def _load_widgets(self, settings: Settings) -> None:
        self._populate_devices(settings.device_name)
        self._set_combo(self.lowest, settings.lowest_note)
        for widget in (
            self.silence,
            self.attack,
            self.confidence,
            self.octave,
            self.repeat_octave,
            self.pitch_bend,
            self.bend,
            self.midi_channel,
            self.test_mode,
            self.end_drum,
        ):
            widget.blockSignals(True)
        self.silence.setValue(settings.silence_db)
        self.attack.setValue(settings.attack_db)
        self.confidence.setValue(settings.confidence)
        self.octave.setValue(settings.octave)
        self.repeat_octave.setChecked(settings.repeat_octave)
        self.pitch_bend.setChecked(settings.pitch_bend)
        self.bend.setValue(settings.bend_semitones)
        self.midi_channel.setValue(settings.midi_channel)
        self.test_mode.setChecked(settings.test_mode)
        self._set_combo(self.end_drum, settings.end_drum)
        for widget in (
            self.silence,
            self.attack,
            self.confidence,
            self.octave,
            self.repeat_octave,
            self.pitch_bend,
            self.bend,
            self.midi_channel,
            self.test_mode,
            self.end_drum,
        ):
            widget.blockSignals(False)
        self._channels_for_current_device(settings.input_channel)
        self._update_hints()

    def _populate_devices(self, select: str | None) -> None:
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        try:
            self._devices = self.engine.devices()
        except Exception as exc:
            self._devices = []
            self.statusBar().showMessage(str(exc))
        for device in self._devices:
            self.device_combo.addItem(f"{device.name}  ({device.channels} in)", device.name)
        if self._devices:
            self.device_combo.setCurrentIndex(self._device_index(select))
        self.device_combo.blockSignals(False)
        self.start_button.setEnabled(bool(self._devices))

    def _device_index(self, select: str | None) -> int:
        if select:
            for row, device in enumerate(self._devices):
                if device.name == select:
                    return row
        for row, device in enumerate(self._devices):
            if "Fireface" in device.name:
                return row
        return 0

    def _channels_for_current_device(self, preferred: int) -> None:
        device = self._selected_device()
        count = device.channels if device else 1
        self.channel_combo.blockSignals(True)
        self.channel_combo.clear()
        for channel in range(count):
            self.channel_combo.addItem(f"Input {channel + 1}", channel)
        choice = min(preferred, count - 1)
        self.channel_combo.setCurrentIndex(max(0, choice))
        self.channel_combo.blockSignals(False)

    def _selected_device(self):
        name = self.device_combo.currentData()
        for device in self._devices:
            if device.name == name:
                return device
        return None

    def _set_combo(self, combo: QComboBox, value: int) -> None:
        combo.blockSignals(True)
        index = combo.findData(value)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)

    def _collect(self) -> Settings:
        base = self.engine.settings
        device_name = self.device_combo.currentData()
        channel = self.channel_combo.currentData()
        lowest = self.lowest.currentData()
        return replace(
            base,
            device_name=None if device_name is None else str(device_name),
            input_channel=0 if channel is None else int(channel),
            octave=self.octave.value(),
            repeat_octave=self.repeat_octave.isChecked(),
            lowest_note=40 if lowest is None else int(lowest),
            silence_db=self.silence.value(),
            attack_db=self.attack.value(),
            confidence=self.confidence.value(),
            pitch_bend=self.pitch_bend.isChecked(),
            bend_semitones=self.bend.value(),
            test_mode=self.test_mode.isChecked(),
            end_drum=str(self.end_drum.currentData() or "snare"),
            midi_channel=self.midi_channel.value(),
        )

    def _persist(self, settings: Settings) -> None:
        stored_name = settings.device_name
        saved_missing = self._saved.device_name and not any(
            device.name == self._saved.device_name for device in self._devices
        )
        if not self._device_touched and saved_missing:
            stored_name = self._saved.device_name
        to_store = replace(settings, device_name=stored_name)
        save_settings(to_store)
        self._saved = to_store

    def _device_changed(self) -> None:
        self._device_touched = True
        self._channels_for_current_device(0)
        self._setting_changed()

    def _reload_devices(self) -> None:
        current = self.device_combo.currentData() or self._saved.device_name
        channel = self.channel_combo.currentData() or 0
        self._populate_devices(None if current is None else str(current))
        self._channels_for_current_device(int(channel))
        self._setting_changed()

    def _setting_changed(self) -> None:
        settings = self._collect()
        self._update_hints()
        try:
            self.engine.apply(settings)
        except Exception as exc:
            self.statusBar().showMessage(str(exc))
            self._sync_button()
            return
        self._persist(settings)
        self._sync_button()

    def _update_hints(self) -> None:
        settings = self._collect()
        window = analysis_window(settings.lowest_note, settings.sample_rate, settings.hop_size)
        ms = latency_ms(window, settings.sample_rate)
        self.window_label.setText(
            f"Window {window} samples · first note after about {ms:.0f} ms"
        )
        semitones = settings.octave * 12
        self.octave_hint.setText(f"{semitones:+d} semitones")
        self.bend.setEnabled(settings.pitch_bend and not settings.test_mode)
        self.pitch_bend.setEnabled(not settings.test_mode)
        self.end_drum.setEnabled(settings.test_mode)

    def _show_plot(self, hops) -> None:
        high = None
        if self._file_samples is not None and hops:
            band = high_band_db(self._file_samples, self._file_rate, self.engine.settings.hop_size)
            if len(band) >= len(hops):
                high = band[: len(hops)]
        self.plot.set_hops(hops, high)

    def _open_recording(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self,
            "Open recording",
            str(take_directory()),
            "Recordings (*.wav *.csv)",
        )
        if not path:
            return
        self._load_recording(path)

    def _load_recording(self, path: str) -> None:
        file = Path(path)
        try:
            if file.suffix.lower() == ".wav":
                samples, rate = read_wav(file)
                self._file_samples = samples
                self._file_rate = rate
                self._file_hops = None
            else:
                _meta, hops = load_take(file)
                self._file_samples = None
                self._file_hops = hops
            self._file_path = file
            self.analyze_button.setEnabled(True)
            self._analyze_open_file()
        except (OSError, ValueError) as exc:
            self.record_label.setText(str(exc))

    def _analyze_open_file(self) -> None:
        if self._file_path is None:
            return
        settings = self._collect()
        try:
            if self._file_samples is not None:
                hops = analyze_samples(self._file_samples, self._file_rate, settings)
            elif self._file_hops is not None:
                hops = recount_gate(
                    self._file_hops, settings.silence_db, settings.attack_db, settings.release_hops
                )
            else:
                return
        except (OSError, ValueError) as exc:
            self.record_label.setText(str(exc))
            return
        self._show_plot(hops)
        heard = [(hop.time_s, hop.edge) for hop in hops if hop.edge]
        self.record_label.setText(
            f"{summary_line(heard)}\n{self._file_path.name} · attack {settings.attack_db:.1f} dB"
        )
        self.record_label.setToolTip(str(self._file_path))

    def _toggle_record(self) -> None:
        if self._writer is not None:
            self._finish_recording()
            return
        if not self.engine.running:
            self.record_label.setText("Start listening, then record.")
            return
        self.engine.begin_debug()
        try:
            self._writer = TakeWriter(new_take_path(), meta_from_settings(self.engine.settings))
            self._pcm = PcmBuffer()
        except OSError as exc:
            self.engine.end_debug()
            self._pcm = None
            self.record_label.setText(str(exc))
            return
        self.record_button.setText("Stop recording")
        self.record_label.setText("Recording 0 s of 40")

    def _finish_recording(self) -> None:
        writer = self._writer
        pcm = self._pcm
        self._writer = None
        self._pcm = None
        self.record_button.setText("Record debug")
        if writer is None:
            return
        try:
            rows = self.engine.end_debug()
            writer.write(rows)
            if pcm is not None:
                pcm.add(rows)
            writer.close()
            audio = pcm.concat() if pcm is not None else None
            wav_path = writer.path.with_suffix(".wav")
            if audio is not None and audio.size:
                write_wav(wav_path, audio, self.engine.settings.sample_rate)
                self._file_samples = audio
                self._file_rate = self.engine.settings.sample_rate
                self._file_hops = None
                self._file_path = wav_path
                self.analyze_button.setEnabled(True)
            _meta, hops = load_take(writer.path)
            text = format_report(hops, writer.meta.silence_db, writer.meta.attack_db, writer.meta.release_hops)
            writer.path.with_suffix(".txt").write_text(text + "\n", encoding="utf-8")
            heard = [(hop.time_s, hop.edge) for hop in hops if hop.edge]
            self._show_plot(hops)
            shown = wav_path.name if audio is not None and audio.size else writer.path.name
            self.record_label.setText(f"{summary_line(heard)}\n{shown}")
            self.record_label.setToolTip(str(wav_path if audio is not None and audio.size else writer.path))
        except OSError as exc:
            self.record_label.setText(str(exc))

    def _toggle(self) -> None:
        if self.engine.running:
            if self._writer is not None:
                self._finish_recording()
            self.engine.stop()
        else:
            self.engine.apply(self._collect())
            try:
                self.engine.start()
            except Exception as exc:
                self.statusBar().showMessage(str(exc))
        self._sync_button()
        self._refresh()

    def _sync_button(self) -> None:
        self.start_button.setText("Stop" if self.engine.running else "Start")
        self.start_button.setEnabled(bool(self._devices) or self.engine.running)

    def _refresh(self) -> None:
        snap = self.engine.snapshot()
        now = time.monotonic()
        if snap.peak >= 0.98:
            self._clip_until = now + 0.6
        clipping = now < self._clip_until
        shown_db = snap.rms_db if snap.running else -120.0
        self.meter.set_level(shown_db, clipping and snap.running)
        if snap.running:
            self.level_label.setText(f"{snap.rms_db:5.1f} dB")
        else:
            self.level_label.setText("— dB")

        if snap.running and self.engine.settings.test_mode:
            self.note_label.setText("ON" if snap.gate_open else "OFF")
            end = "snare" if self.engine.settings.end_drum == "snare" else "hi-hat"
            heard = "—"
            if snap.heard_midi > 0:
                heard = f"{note_name(int(round(snap.heard_midi)))} · {midi_to_hz(snap.heard_midi):.1f} Hz"
            state = "open" if snap.gate_open else "closed"
            self.detail_label.setText(
                "\n".join(
                    [
                        f"gate {state}",
                        f"channel 10 · kick at start, {end} at end",
                        f"heard  {heard}",
                    ]
                )
            )
        elif snap.running and snap.outgoing_note is not None:
            self.note_label.setText(note_name(snap.outgoing_note))
            heard = "—"
            if snap.heard_midi > 0:
                heard = f"{note_name(int(round(snap.heard_midi)))} · {midi_to_hz(snap.heard_midi):.1f} Hz"
            bend = (
                "pitch bend off"
                if not self.engine.settings.pitch_bend
                else f"bend {snap.bend_cents:+.0f} cents"
            )
            state = "open" if snap.gate_open else "closed"
            self.detail_label.setText(
                "\n".join(
                    [
                        f"gate {state}",
                        f"heard  {heard}",
                        f"confidence  {snap.confidence:.2f}",
                        f"MIDI {snap.outgoing_note} · {bend}",
                    ]
                )
            )
        else:
            self.note_label.setText("—")
            if snap.running:
                state = "open" if snap.gate_open else "closed"
                self.detail_label.setText(f"Listening\ngate {state}")
            else:
                self.detail_label.setText("Stopped")

        if snap.error:
            message = snap.error
        elif self.engine.midi_error:
            message = self.engine.midi_error
        elif snap.status:
            message = snap.status
        elif snap.running and self.engine.settings.test_mode:
            end = "snare" if self.engine.settings.end_drum == "snare" else "hi-hat"
            message = f"Gate test · channel 10 · kick at start, {end} at end"
        elif snap.running:
            message = f"Listening · {self.engine.port_name}"
        else:
            message = f"Stopped · {self.engine.port_name}"
        self.statusBar().showMessage(message)

    def timerEvent(self, event) -> None:
        del event
        if self._writer is not None:
            try:
                rows = self.engine.drain_debug()
                self._writer.write(rows)
                if self._pcm is not None:
                    self._pcm.add(rows)
            except OSError as exc:
                self._writer = None
                self._pcm = None
                self.record_button.setText("Record debug")
                self.record_label.setText(str(exc))
            else:
                if not self.engine.debug_recording():
                    self._finish_recording()
                else:
                    done, total = self.engine.debug_counts()
                    hop = self.engine.settings.hop_size
                    rate = self.engine.settings.sample_rate
                    elapsed = done * hop / rate
                    length = total * hop / rate
                    self.record_label.setText(f"Recording {elapsed:.0f} s of {length:.0f}")
        self._refresh()

    def closeEvent(self, event) -> None:
        if self._writer is not None:
            self._finish_recording()
        self._persist(self._collect())
        self.engine.shutdown()
        event.accept()
