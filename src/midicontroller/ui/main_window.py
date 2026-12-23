import sys
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

_MODE_BUTTON = """
QPushButton {
    font-size: 16px;
    font-weight: 600;
    padding: 10px 16px;
    border-radius: 8px;
    border: 1px solid palette(mid);
    background: palette(button);
    color: palette(button-text);
}
QPushButton:checked {
    color: white;
    border-color: %s;
    background: %s;
}
"""

_PLAIN_TITLE = "font-size: 22px; font-weight: 700;"
_RETRO_TITLE = 'font-family: Menlo; font-size: 22px; font-weight: 700; color: #39ff6a;'
_RETRO_MODE = """
QPushButton {
    font-size: 16px;
    font-weight: 600;
    padding: 10px 16px;
    border-radius: 8px;
    border: 1px solid #1f9a44;
    background: #062406;
    color: #39ff6a;
}
QPushButton:checked {
    color: #031003;
    border-color: #39ff6a;
    background: #39ff6a;
}
"""

from midicontroller.analyze import analyze_samples, high_band_db
from midicontroller.clock import describe
from midicontroller.debug_log import (
    DEBUG_SECONDS,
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
from midicontroller.notes import (
    cents_off,
    latency_ms,
    midi_to_hz,
    note_name,
    pitch_window,
    quantize_midi,
)
from midicontroller.settings import LOWEST_NOTE_CHOICES, Settings, at_start_part, resolve_mode, save_settings
from midicontroller.songs import (
    EMPTY_SONG,
    add_song,
    load_songbook,
    remember,
    save_songbook,
    settings_from_song,
    song_for_program,
)
from midicontroller.ui import look
from midicontroller.ui.lamps import TriggerLamp
from midicontroller.ui.parts import PartPedals
from midicontroller.ui.meter import LevelMeter, ThresholdMeter
from midicontroller.ui.steps import SequenceSteps
from midicontroller.ui.take_plot import TakePlot
from midicontroller.ui.tuner import TunerBar


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Bass Converter")
    window = MainWindow()
    window.show()
    return app.exec()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Bass Converter")
        self.resize(880, 920)
        self._editor_mode = 2
        self._handled_patch: int | None = None
        self._book = load_songbook()
        save_songbook(self._book)
        self._song_guard = False
        self._saved = at_start_part(settings_from_song(self._book))
        self.engine = Engine(self._saved)
        self._devices = []
        self._device_touched = False
        self._clip_until = 0.0
        self._midi_shown: tuple[str, ...] = ()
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
        outer = QVBoxLayout(central)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(16)
        outer.addWidget(self._mode_bar())
        columns = QHBoxLayout()
        columns.setSpacing(16)
        self._columns = columns
        settings = QScrollArea()
        settings.setWidgetResizable(True)
        settings.setFrameShape(QScrollArea.Shape.NoFrame)
        settings.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        settings.setMinimumWidth(340)
        settings.setWidget(self._settings_box())
        self._settings_scroll = settings
        columns.addWidget(settings, 0)
        columns.addWidget(self._readout_box(), 1)
        outer.addLayout(columns, 1)

    def _mode_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("modeBar")
        layout = QVBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.song_title = QLabel(self._book.current or "—")
        self.song_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.song_title.setStyleSheet(_PLAIN_TITLE)
        self.song_title.setToolTip("The song that is selected. This stays visible while the settings scroll.")
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(self.song_title, 1)
        self.part_pedals = PartPedals()
        self.part_pedals.chosen.connect(self._part_chosen)
        title_row.addWidget(self.part_pedals)
        self.settings_button = QPushButton("Settings")
        self.settings_button.setMinimumHeight(36)
        self.settings_button.setToolTip(
            "Audio device, the bass, kick and snare channels, and the FCB1010 MIDI input."
        )
        self.settings_button.clicked.connect(self._open_settings)
        title_row.addWidget(self.settings_button)
        layout.addLayout(title_row)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.mode_stop = QPushButton("Stop")
        self.mode_song = QPushButton("Song")
        self.tuner = QPushButton("Tuner · mute")
        self.mode_stop.setToolTip("Close the bass input. No MIDI.")
        self.mode_song.setToolTip("Open the bass input and convert it to MIDI for the current song.")
        self.tuner.setToolTip(
            "Open the bass input and show the note, down to a low B. "
            "No MIDI. The song's lowest note does not apply."
        )
        for button in (self.mode_stop, self.mode_song, self.tuner):
            button.setCheckable(True)
            button.setMinimumHeight(52)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.mode_stop.setStyleSheet(_MODE_BUTTON % ("#4a5568", "#4a5568"))
        self.mode_song.setStyleSheet(_MODE_BUTTON % ("#1e7a4a", "#1e7a4a"))
        self.tuner.setStyleSheet(_MODE_BUTTON % ("#9a6412", "#9a6412"))
        self._modes = QButtonGroup(self)
        self._modes.setExclusive(True)
        self._modes.addButton(self.mode_stop, 0)
        self._modes.addButton(self.mode_song, 1)
        self._modes.addButton(self.tuner, 2)
        self.mode_stop.setChecked(True)
        self._modes.idClicked.connect(self._mode_clicked)
        self.mode_caption = QLabel("Stopped")
        self.mode_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.clock_label = QLabel("Clock —")
        self.clock_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.clock_label.setToolTip(
            "MainStage sends MIDI clock to bass2clock. "
            "Add a concert-level External Instrument, set its MIDI output to bass2clock, "
            "and turn on Send MIDI Clock. Press play in MainStage."
        )
        row.addWidget(self.mode_stop)
        row.addWidget(self.mode_song)
        row.addWidget(self.tuner)
        layout.addLayout(row)
        layout.addWidget(self.mode_caption)
        layout.addWidget(self.clock_label)
        self.mode_bar = bar
        return bar

    def _settings_box(self) -> QWidget:
        panel = QWidget()
        panel.setMinimumWidth(320)
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)
        self._settings_panel = panel
        self._settings_layout = outer

        song = QGroupBox("Song")
        song_form = QFormLayout(song)
        self.song_combo = QComboBox()
        self.song_combo.setToolTip("Settings for this song. The audio device stays as it is.")
        self.song_combo.currentIndexChanged.connect(self._song_changed)
        self.song_pc = QSpinBox()
        self.song_pc.setRange(0, 128)
        self.song_pc.setSpecialValueText("Off")
        self.song_pc.setToolTip(
            "Program change on bass2clock that selects this song. "
            "The foot controller uses its own input and does not select songs."
        )
        self.song_pc.valueChanged.connect(self._setting_changed)
        self.start_part = QComboBox()
        self.start_part.addItem("1", 1)
        self.start_part.addItem("2", 2)
        self.start_part.addItem("3", 3)
        self.start_part.setToolTip(
            "The part selected when this song is chosen. "
            "A part pedal can change it until the next song."
        )
        self.start_part.currentIndexChanged.connect(self._start_part_changed)
        self.bass_convert = QCheckBox("Bass")
        self.bass_convert.setToolTip("Convert the bass to MIDI while this song is selected.")
        self.bass_convert.toggled.connect(self._setting_changed)
        self.drums_convert = QCheckBox("Drums")
        self.drums_convert.setToolTip(
            "Send kick and snare for this song, from the channels in Settings. "
            "The notes below go out on channel 10. Other songs leave this off."
        )
        self.drums_convert.toggled.connect(self._setting_changed)
        convert_row = QWidget()
        convert_layout = QHBoxLayout(convert_row)
        convert_layout.setContentsMargins(0, 0, 0, 0)
        convert_layout.addWidget(self.bass_convert)
        convert_layout.addWidget(self.drums_convert)
        convert_layout.addStretch(1)
        self.empty_patch = QCheckBox("Empty patch")
        self.empty_patch.setToolTip(
            "Programs on bass2clock that belong to no song select this one and send no bass notes. "
            "Turning it off here gives that role back to Empty."
        )
        self.empty_patch.toggled.connect(self._empty_toggled)
        self.patch_label = QLabel("Patch —")
        new_song = QPushButton("New song")
        new_song.clicked.connect(self._new_song)
        song_form.addRow(self.song_combo)
        song_form.addRow("Program", self.song_pc)
        song_form.addRow("Start part", self.start_part)
        song_form.addRow("Convert", convert_row)
        self.kick_note = self._note_combo("MIDI note for the kick, on channel 10.")
        self.snare_note = self._note_combo("MIDI note for the snare, on channel 10.")
        self.drum_notes = QWidget()
        notes = QVBoxLayout(self.drum_notes)
        notes.setContentsMargins(0, 0, 0, 0)
        notes.setSpacing(6)
        note_row = QHBoxLayout()
        note_row.setContentsMargins(0, 0, 0, 0)
        note_row.addWidget(QLabel("Kick"))
        note_row.addWidget(self.kick_note, 1)
        note_row.addWidget(QLabel("Snare"))
        note_row.addWidget(self.snare_note, 1)
        notes.addLayout(note_row)
        self.drum_notes.setVisible(False)
        song_form.addRow(self.drum_notes)
        song_form.addRow(self.empty_patch)
        song_form.addRow(self.patch_label)
        song_form.addRow(new_song)
        self._fill_songs()

        audio = QGroupBox("Audio")
        audio_form = QFormLayout(audio)
        self.device_combo = QComboBox()
        self.device_combo.currentIndexChanged.connect(self._device_changed)
        self.channel_combo = QComboBox()
        self.channel_combo.setToolTip("Bass input on the selected device. This channel is converted to MIDI.")
        self.channel_combo.currentIndexChanged.connect(self._setting_changed)
        self.kick_combo = QComboBox()
        self.kick_combo.setToolTip("Kick input on the same device. Saved for the drum layer.")
        self.kick_combo.currentIndexChanged.connect(self._setting_changed)
        self.snare_combo = QComboBox()
        self.snare_combo.setToolTip("Snare input on the same device. Saved for the drum layer.")
        self.snare_combo.currentIndexChanged.connect(self._setting_changed)
        self.kick_level = QDoubleSpinBox()
        self.kick_level.setRange(-60.0, 0.0)
        self.kick_level.setDecimals(1)
        self.kick_level.setSingleStep(1.0)
        self.kick_level.setSuffix(" dB")
        self.kick_level.setToolTip(
            "Trigger threshold, not a gain. A peak at or above this mark triggers the kick."
        )
        self.kick_level.valueChanged.connect(self._setting_changed)
        self.kick_meter = ThresholdMeter()
        self.snare_level = QDoubleSpinBox()
        self.snare_level.setRange(-60.0, 0.0)
        self.snare_level.setDecimals(1)
        self.snare_level.setSingleStep(1.0)
        self.snare_level.setSuffix(" dB")
        self.snare_level.setToolTip(
            "Trigger threshold, not a gain. A peak at or above this mark triggers the snare."
        )
        self.snare_level.valueChanged.connect(self._setting_changed)
        self.snare_meter = ThresholdMeter()
        self.output_combo = QComboBox()
        self.output_combo.setToolTip(
            "Playback channel for the monitor. Output 1 is the first channel in TotalMix. "
            "The bass goes to that one channel."
        )
        self.output_combo.currentIndexChanged.connect(self._setting_changed)
        refresh = QPushButton("Refresh devices")
        refresh.clicked.connect(self._reload_devices)
        self.monitor = QSlider(Qt.Orientation.Horizontal)
        self.monitor.setRange(0, 100)
        self.monitor.setSingleStep(1)
        self.monitor.setPageStep(5)
        self.monitor.setToolTip(
            "How loud the bass is on the chosen output. 100% matches the input. "
            "The sound leaves with each block, before the note has a name."
        )
        self.monitor.valueChanged.connect(self._setting_changed)
        self.monitor_label = QLabel("0%")
        self.monitor_label.setMinimumWidth(40)
        monitor_row = QWidget()
        monitor_layout = QHBoxLayout(monitor_row)
        monitor_layout.setContentsMargins(0, 0, 0, 0)
        monitor_layout.addWidget(self.monitor)
        monitor_layout.addWidget(self.monitor_label)
        audio_form.addRow("Device", self.device_combo)
        audio_form.addRow("Bass", self.channel_combo)
        audio_form.addRow("Kick", self.kick_combo)
        audio_form.addRow("Kick threshold", self._threshold_row(self.kick_level, self.kick_meter))
        audio_form.addRow("Snare", self.snare_combo)
        audio_form.addRow("Snare threshold", self._threshold_row(self.snare_level, self.snare_meter))
        audio_form.addRow("Output", self.output_combo)
        audio_form.addRow("Monitor", monitor_row)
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
        self.quantize = QComboBox()
        self.quantize.addItem("Off", "off")
        self.quantize.addItem("Beat", "beat")
        self.quantize.addItem("2 beats", "two")
        self.quantize.addItem("Bar", "bar")
        self.quantize.setToolTip(
            "Send the note on the next beat, two beats, or bar of the MIDI clock. "
            "A bar is four beats. The note also ends on a grid line. "
            "Off sends it as soon as the pitch is found. Without a running clock it goes out immediately."
        )
        self.quantize.currentIndexChanged.connect(self._setting_changed)
        midi_form.addRow("Octave", octave_row)
        midi_form.addRow(self.pitch_bend)
        midi_form.addRow("Bend range", self.bend)
        midi_form.addRow("Quantize", self.quantize)

        pedals = QGroupBox("Pedals")
        pedal_form = QFormLayout(pedals)
        self.midi_input = QComboBox()
        self.midi_input.setToolTip(
            "The FCB1010. MainStage listens only to bass2midi, "
            "so the three program numbers never reach it."
        )
        self.midi_input.currentIndexChanged.connect(self._setting_changed)
        self._mode_pcs = []
        for number in (1, 2, 3):
            spin = QSpinBox()
            spin.setRange(0, 128)
            spin.setSpecialValueText("Off")
            spin.setToolTip(
                f"Program change that selects part {number}. "
                "Press the pedal and use the number shown below."
            )
            spin.valueChanged.connect(self._setting_changed)
            self._mode_pcs.append(spin)
            pedal_form.addRow(f"Program {number}", spin)
        self._mode_buttons = []
        self._repeat_modes = QButtonGroup(self)
        self._repeat_modes.setExclusive(True)
        button_row = QWidget()
        button_layout = QHBoxLayout(button_row)
        button_layout.setContentsMargins(0, 0, 0, 0)
        for number in (1, 2, 3):
            button = QPushButton(str(number))
            button.setCheckable(True)
            button.setToolTip(f"Part {number}")
            self._repeat_modes.addButton(button, number)
            self._mode_buttons.append(button)
            button_layout.addWidget(button)
        self._mode_buttons[1].setChecked(True)
        self._repeat_modes.idClicked.connect(self._repeat_mode_clicked)
        self.mode_repeat = QComboBox()
        self.mode_repeat.addItem("Off", "off")
        self.mode_repeat.addItem("From the third", "third")
        self.mode_repeat.addItem("From the second", "second")
        self.mode_repeat.setToolTip(
            "Off keeps the played pitch. From the third waits two notes, then alternates. "
            "From the second alternates immediately."
        )
        self.mode_repeat.currentIndexChanged.connect(self._setting_changed)
        self.mode_velocity = QSpinBox()
        self.mode_velocity.setRange(1, 127)
        self.mode_velocity.setToolTip("How hard the notes in this part are. 127 is loudest.")
        self.mode_velocity.valueChanged.connect(self._setting_changed)
        self.mode_channel = QSpinBox()
        self.mode_channel.setRange(1, 16)
        self.mode_channel.setToolTip(
            "MainStage can put a different sound on this channel. "
            "A note that is still sounding is released on its old channel."
        )
        self.mode_channel.valueChanged.connect(self._setting_changed)
        self.part_drums = QCheckBox("Forward drums")
        self.part_drums.setVisible(False)
        self.part_drums.setToolTip(
            "This part sends the kick and snare. The other parts still show the hit, in red, and do not send it."
        )
        self.part_drums.toggled.connect(self._setting_changed)
        self.sequence_on = QCheckBox("On")
        self.sequence_on.setToolTip(
            "Follow the written line on the quantize grid. Off plays the bass itself."
        )
        self.sequence_on.toggled.connect(self._setting_changed)
        self.sequence_edit = QLineEdit()
        self.sequence_edit.setPlaceholderText("D2 E2 A2 F2")
        self.sequence_edit.setToolTip(
            "One written note per quantize step. The line is saved with this part. "
            "It plays only while On is checked. The first note starts it on the next grid. "
            "An octave above still matches. A wrong note or a missed step leaves the line."
        )
        self.sequence_edit.textChanged.connect(self._setting_changed)
        sequence_row = QWidget()
        sequence_layout = QHBoxLayout(sequence_row)
        sequence_layout.setContentsMargins(0, 0, 0, 0)
        sequence_layout.addWidget(self.sequence_on)
        sequence_layout.addWidget(self.sequence_edit, 1)
        self.sequence_label = QLabel("")
        self.pedal_label = QLabel("Last program —")
        self.pedal_label.setWordWrap(True)
        pedal_form.addRow("Part", button_row)
        pedal_form.addRow("Repeat", self.mode_repeat)
        pedal_form.addRow("Velocity", self.mode_velocity)
        pedal_form.addRow("Channel", self.mode_channel)
        pedal_form.addRow(self.part_drums)
        pedal_form.addRow("Sequence", sequence_row)
        pedal_form.addRow(self.sequence_label)
        pedal_form.addRow(self.pedal_label)

        self.test_group = QGroupBox("Test")
        self.test_group.setVisible(False)
        test_layout = QVBoxLayout(self.test_group)
        test_form_host = QWidget()
        test_form = QFormLayout(test_form_host)
        test_form.setContentsMargins(0, 0, 0, 0)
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
        test_form.addRow(self.test_mode)
        test_form.addRow("End drum", self.end_drum)
        self.record_button = QPushButton("Record debug")
        self.record_button.setToolTip(
            "Save 3 minutes of the bass as WAV, plus the measurements. "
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
        self.record_label = QLabel("Saves 3 minutes of audio and measurements.")
        self.record_label.setWordWrap(True)
        test_layout.addWidget(test_form_host)
        test_layout.addWidget(self.record_button)
        test_layout.addWidget(self.open_button)
        test_layout.addWidget(self.analyze_button)
        test_layout.addWidget(self.record_label)
        self.midi_monitor = QCheckBox("MIDI monitor")
        self.midi_monitor.setToolTip(
            "Show notes, program changes and controllers from the pedals and from bass2clock. "
            "Clock ticks stay hidden. The same lines are written to midi.csv."
        )
        self.midi_monitor.toggled.connect(self._midi_monitor_toggled)
        self.midi_log = QPlainTextEdit()
        self.midi_log.setReadOnly(True)
        self.midi_log.setFixedHeight(160)
        self.midi_log.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.midi_log.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.midi_log.setVisible(False)
        self.midi_log.setToolTip("Scroll to older lines. The newest stay at the bottom. Also saved as midi.csv.")
        test_layout.addWidget(self.midi_monitor)
        test_layout.addWidget(self.midi_log)

        self._setup_dialog = QDialog(self)
        self._setup_dialog.setWindowTitle("Settings")
        self._setup_dialog.setMinimumWidth(440)
        setup = QVBoxLayout(self._setup_dialog)
        setup.addWidget(audio)
        lights = QGroupBox("Lights")
        lights_form = QFormLayout(lights)
        self.idle_cue = QSpinBox()
        self.idle_cue.setRange(0, 999)
        self.idle_cue.setToolTip(
            "The rest cue for every song. Sent as /cue to 127.0.0.1 port 9000 "
            "while the current part does not forward drums. "
            "With forward on, a kick sends 4, a snare sends 6, and both quiet sends 1."
        )
        self.idle_cue.valueChanged.connect(self._setting_changed)
        lights_form.addRow("Idle cue", self.idle_cue)
        setup.addWidget(lights)
        fcb = QGroupBox("FCB1010")
        fcb_form = QFormLayout(fcb)
        fcb_form.addRow("MIDI input", self.midi_input)
        setup.addWidget(fcb)
        self.retro_look = QCheckBox("Retro look")
        self.retro_look.setToolTip(
            "Green phosphor and a terminal font, the same screen as the Art-Net desk."
        )
        self.retro_look.toggled.connect(self._setting_changed)
        setup.addWidget(self.retro_look)
        self.show_test = QCheckBox("Show test window")
        self.show_test.setToolTip("Record, analyze, the gate test and the MIDI monitor.")
        self.show_test.toggled.connect(self._setting_changed)
        setup.addWidget(self.show_test)
        close_settings = QPushButton("Close")
        close_settings.clicked.connect(self._setup_dialog.hide)
        setup.addWidget(close_settings)

        outer.addWidget(song)
        outer.addWidget(measure)
        outer.addWidget(midi)
        outer.addWidget(pedals)
        outer.addWidget(self.test_group)
        outer.addStretch(1)
        return panel

    def _readout_box(self) -> QWidget:
        box = QGroupBox("Signal")
        box.setObjectName("signalPanel")
        self.signal_box = box
        layout = QVBoxLayout(box)
        self.meter = LevelMeter()
        self.level_label = QLabel("— dB")
        self.level_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.note_label = QLabel("—")
        self.note_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = QFont("Menlo", 64)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.note_label.setFont(font)
        self.tuner_bar = TunerBar()
        self.tuner_bar.setVisible(False)
        self.detail_label = QLabel("Stopped")
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setWordWrap(True)
        layout.addWidget(self.meter)
        layout.addWidget(self.level_label)
        self.drum_lamps = QWidget()
        lamp_layout = QHBoxLayout(self.drum_lamps)
        lamp_layout.setContentsMargins(0, 0, 0, 0)
        lamp_layout.setSpacing(8)
        self.kick_lamp = TriggerLamp("Kick")
        self.snare_lamp = TriggerLamp("Snare")
        self.kick_lamp.setToolTip(
            "Green when the kick is sent. Red when this part holds it back. "
            "Click to send the kick note on channel 10 at this part's velocity."
        )
        self.snare_lamp.setToolTip(
            "Green when the snare is sent. Red when this part holds it back. "
            "Click to send the snare note on channel 10 at this part's velocity."
        )
        self.kick_lamp.clicked.connect(lambda: self._preview_drum("kick"))
        self.snare_lamp.clicked.connect(lambda: self._preview_drum("snare"))
        lamp_layout.addWidget(self.kick_lamp)
        lamp_layout.addWidget(self.snare_lamp)
        self.drum_lamps.setVisible(False)
        layout.addWidget(self.drum_lamps)
        layout.addStretch(1)
        layout.addWidget(self.note_label)
        self.steps = SequenceSteps()
        self.steps.setVisible(False)
        self.steps.setToolTip("One block per step of this part's sequence. The current step is lit.")
        layout.addWidget(self.steps)
        layout.addWidget(self.tuner_bar)
        layout.addWidget(self.detail_label)
        self.plot = TakePlot()
        self.plot_label = QLabel(
            "Scroll to zoom, drag to move, double-click to fit. "
            "Green is level, blue is brightness above 1 kHz, the pale line is pitch. "
            "Yellow starts a note."
        )
        self.plot_label.setWordWrap(True)
        self.recording_box = QGroupBox("Recording")
        recording = QVBoxLayout(self.recording_box)
        recording.addWidget(self.plot)
        recording.addWidget(self.plot_label)
        self.recording_box.setVisible(False)
        layout.addWidget(self.recording_box)
        return box

    def _load_widgets(self, settings: Settings) -> None:
        self._populate_devices(settings.device_name)
        self._set_combo(self.lowest, settings.lowest_note)
        for widget in (
            self.silence,
            self.attack,
            self.confidence,
            self.octave,
            self.pitch_bend,
            self.bend,
            self.quantize,
            self.mode_repeat,
            self.mode_velocity,
            self.mode_channel,
            *self._mode_pcs,
            self.monitor,
            self.kick_level,
            self.snare_level,
            self.test_mode,
            self.mode_stop,
            self.tuner,
            self.mode_song,
            self.end_drum,
            self.song_pc,
            self.start_part,
            self.empty_patch,
            self.bass_convert,
            self.drums_convert,
            self.kick_note,
            self.snare_note,
            self.idle_cue,
            self.retro_look,
            self.show_test,
        ):
            widget.blockSignals(True)
        self.silence.setValue(settings.silence_db)
        self.attack.setValue(settings.attack_db)
        self.confidence.setValue(settings.confidence)
        self.octave.setValue(settings.octave)
        self.pitch_bend.setChecked(settings.pitch_bend)
        self.bend.setValue(settings.bend_semitones)
        self._set_combo(self.quantize, settings.quantize)
        for spin, number in zip(self._mode_pcs, (1, 2, 3), strict=True):
            spin.setValue(getattr(settings, f"mode{number}_pc"))
        self._show_mode(settings)
        self.monitor.setValue(int(round(settings.monitor_volume * 100)))
        self.kick_level.setValue(settings.kick_db)
        self.snare_level.setValue(settings.snare_db)
        self.test_mode.setChecked(settings.test_mode)
        if self.engine.running and settings.tuner:
            self.tuner.setChecked(True)
        elif self.engine.running:
            self.mode_song.setChecked(True)
        else:
            self.mode_stop.setChecked(True)
        self._set_combo(self.end_drum, settings.end_drum)
        self._set_combo(self.start_part, settings.start_mode if settings.start_mode in (1, 2, 3) else 1)
        idle = self._book.current == self._book.idle_song
        self.empty_patch.setChecked(idle)
        self.bass_convert.setChecked(False if idle else settings.sends_midi)
        self.bass_convert.setEnabled(not idle)
        self.drums_convert.setChecked(settings.sends_drums)
        self.kick_note.setCurrentIndex(max(0, self.kick_note.findData(settings.kick_note)))
        self.snare_note.setCurrentIndex(max(0, self.snare_note.findData(settings.snare_note)))
        self.idle_cue.setValue(settings.idle_cue)
        self.retro_look.setChecked(settings.retro_look)
        self.show_test.setChecked(settings.show_test)
        self.song_pc.setEnabled(not idle)
        self.song_pc.setValue(0 if idle else settings.song_pc)
        for widget in (
            self.silence,
            self.attack,
            self.confidence,
            self.octave,
            self.pitch_bend,
            self.bend,
            self.quantize,
            self.mode_repeat,
            self.mode_velocity,
            self.mode_channel,
            *self._mode_pcs,
            self.monitor,
            self.kick_level,
            self.snare_level,
            self.test_mode,
            self.mode_stop,
            self.tuner,
            self.mode_song,
            self.end_drum,
            self.song_pc,
            self.start_part,
            self.empty_patch,
            self.bass_convert,
            self.drums_convert,
            self.kick_note,
            self.snare_note,
            self.idle_cue,
            self.retro_look,
            self.show_test,
        ):
            widget.blockSignals(False)
        self._channels_for_current_device(
            settings.input_channel, settings.kick_channel, settings.snare_channel
        )
        self._outputs_for_current_device(settings.monitor_output)
        self._populate_midi_inputs(settings.midi_input_name)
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
        listening = bool(self._devices) or self.engine.running
        self.mode_song.setEnabled(listening)
        self.tuner.setEnabled(listening)

    def _device_index(self, select: str | None) -> int:
        if select:
            for row, device in enumerate(self._devices):
                if device.name == select:
                    return row
        for row, device in enumerate(self._devices):
            if "Fireface" in device.name:
                return row
        return 0

    def _channels_for_current_device(
        self, preferred: int, kick: int | None = None, snare: int | None = None
    ) -> None:
        if kick is None and self.kick_combo.count():
            kick = self.kick_combo.currentData()
        if snare is None and self.snare_combo.count():
            snare = self.snare_combo.currentData()
        self._fill_input(self.channel_combo, preferred)
        self._fill_input(self.kick_combo, 0 if kick is None else int(kick))
        self._fill_input(self.snare_combo, 0 if snare is None else int(snare))

    def _threshold_row(self, spin: QDoubleSpinBox, meter: ThresholdMeter) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        spin.setMaximumWidth(110)
        layout.addWidget(spin)
        layout.addWidget(meter, 1)
        return row

    def _fill_input(self, combo: QComboBox, preferred: int) -> None:
        device = self._selected_device()
        count = device.channels if device else 1
        combo.blockSignals(True)
        combo.clear()
        for channel in range(count):
            combo.addItem(f"Input {channel + 1}", channel)
        combo.setCurrentIndex(min(max(0, preferred), count - 1))
        combo.blockSignals(False)

    def _open_settings(self) -> None:
        self._setup_dialog.show()
        self._setup_dialog.raise_()
        self._setup_dialog.activateWindow()

    def _outputs_for_current_device(self, preferred: int) -> None:
        device = self._selected_device()
        count = device.outputs if device else 0
        self.output_combo.blockSignals(True)
        self.output_combo.clear()
        if count < 1:
            self.output_combo.addItem("No output", 0)
            self.output_combo.setEnabled(False)
        else:
            self.output_combo.setEnabled(True)
            for channel in range(count):
                self.output_combo.addItem(f"Output {channel + 1}", channel)
            choice = min(max(0, preferred), count - 1)
            self.output_combo.setCurrentIndex(choice)
        self.output_combo.blockSignals(False)

    def _selected_device(self):
        name = self.device_combo.currentData()
        for device in self._devices:
            if device.name == name:
                return device
        return None

    def _note_combo(self, tip: str) -> QComboBox:
        box = QComboBox()
        for midi in range(24, 73):
            box.addItem(note_name(midi), midi)
        box.setToolTip(tip)
        box.currentIndexChanged.connect(self._setting_changed)
        return box

    def _set_combo(self, combo: QComboBox, value: int) -> None:
        combo.blockSignals(True)
        index = combo.findData(value)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)

    def _collect(self) -> Settings:
        base = self.engine.settings
        device_name = self.device_combo.currentData()
        channel = self.channel_combo.currentData()
        kick = self.kick_combo.currentData()
        snare = self.snare_combo.currentData()
        lowest = self.lowest.currentData()
        draft = replace(
            base,
            device_name=None if device_name is None else str(device_name),
            input_channel=0 if channel is None else int(channel),
            kick_channel=0 if kick is None else int(kick),
            snare_channel=0 if snare is None else int(snare),
            kick_db=self.kick_level.value(),
            snare_db=self.snare_level.value(),
            monitor_volume=self.monitor.value() / 100.0,
            monitor_output=0 if self.output_combo.currentData() is None else int(self.output_combo.currentData()),
            octave=self.octave.value(),
            lowest_note=40 if lowest is None else int(lowest),
            silence_db=self.silence.value(),
            attack_db=self.attack.value(),
            confidence=self.confidence.value(),
            pitch_bend=self.pitch_bend.isChecked(),
            bend_semitones=self.bend.value(),
            quantize=str(self.quantize.currentData() or "off"),
            song_pc=0 if self.empty_patch.isChecked() else self.song_pc.value(),
            start_mode=1 if self.start_part.currentData() is None else int(self.start_part.currentData()),
            sends_midi=self.bass_convert.isChecked() and not self.empty_patch.isChecked(),
            sends_drums=self.drums_convert.isChecked(),
            kick_note=36 if self.kick_note.currentData() is None else int(self.kick_note.currentData()),
            snare_note=38 if self.snare_note.currentData() is None else int(self.snare_note.currentData()),
            idle_cue=self.idle_cue.value(),
            retro_look=self.retro_look.isChecked(),
            show_test=self.show_test.isChecked(),
            test_mode=self.test_mode.isChecked(),
            tuner=self.tuner.isChecked(),
            end_drum=str(self.end_drum.currentData() or "snare"),
            midi_input_name="" if self.midi_input.currentData() is None else str(self.midi_input.currentData()),
            mode1_pc=self._mode_pcs[0].value(),
            mode2_pc=self._mode_pcs[1].value(),
            mode3_pc=self._mode_pcs[2].value(),
        )
        if self._editor_mode == draft.active_mode:
            draft = replace(
                draft,
                **{
                    f"mode{self._editor_mode}_octave": str(self.mode_repeat.currentData() or "second"),
                    f"mode{self._editor_mode}_velocity": self.mode_velocity.value(),
                    f"mode{self._editor_mode}_channel": self.mode_channel.value(),
                    f"mode{self._editor_mode}_sequence": self.sequence_edit.text(),
                    f"mode{self._editor_mode}_sequence_on": self.sequence_on.isChecked(),
                    f"mode{self._editor_mode}_drums": self.part_drums.isChecked(),
                },
            )
        return resolve_mode(draft)

    def _persist(self, settings: Settings) -> None:
        stored_name = settings.device_name
        saved_missing = self._saved.device_name and not any(
            device.name == self._saved.device_name for device in self._devices
        )
        if not self._device_touched and saved_missing:
            stored_name = self._saved.device_name
        to_store = replace(settings, device_name=stored_name)
        remember(self._book, to_store)
        save_songbook(self._book)
        save_settings(to_store)
        self._saved = to_store

    def _fill_songs(self) -> None:
        self._song_guard = True
        self.song_combo.blockSignals(True)
        self.song_combo.clear()
        for name in self._book.names():
            self.song_combo.addItem(name, name)
        index = self.song_combo.findData(self._book.current)
        self.song_combo.setCurrentIndex(index if index >= 0 else 0)
        self.song_combo.blockSignals(False)
        self._song_guard = False

    def _empty_toggled(self, checked: bool) -> None:
        if self._song_guard:
            return
        if checked:
            previous = self._book.idle_song
            if previous in self._book.songs and previous != self._book.current:
                self._book.songs[previous]["sends_midi"] = True
            self._book.idle_song = self._book.current
            self.song_pc.blockSignals(True)
            self.song_pc.setValue(0)
            self.song_pc.blockSignals(False)
            self.song_pc.setEnabled(False)
            self.bass_convert.blockSignals(True)
            self.bass_convert.setChecked(False)
            self.bass_convert.setEnabled(False)
            self.bass_convert.blockSignals(False)
        elif self._book.idle_song == self._book.current:
            if EMPTY_SONG not in self._book.songs:
                self._book.songs[EMPTY_SONG] = {
                    "sends_midi": False,
                    "song_pc": 0,
                    "quantize": "off",
                    "repeat_octave": False,
                }
            self._book.songs[EMPTY_SONG]["sends_midi"] = False
            self._book.songs[EMPTY_SONG]["song_pc"] = 0
            self._book.idle_song = EMPTY_SONG
            self.song_pc.setEnabled(True)
            self.bass_convert.setEnabled(True)
        else:
            self.song_pc.setEnabled(True)
            self.bass_convert.setEnabled(True)
        self._setting_changed()

    def _apply_patch_program(self) -> None:
        program = self.engine.patch_program
        if program is None:
            return
        self.patch_label.setText(f"Patch {program}")
        if program == self._handled_patch:
            return
        self._handled_patch = program
        title = song_for_program(self._book, program)
        if title is None or title == self._book.current:
            return
        remember(self._book, self._collect())
        self._book.current = title
        self._fill_songs()
        self._show_current_song()

    def _midi_monitor_toggled(self, checked: bool) -> None:
        self.engine.set_midi_monitor(checked, take_directory() / "midi.csv" if checked else None)
        self.midi_log.setVisible(checked)
        self._midi_shown = ()
        if not checked:
            self.midi_log.clear()

    def _song_changed(self) -> None:
        if self._song_guard:
            return
        name = self.song_combo.currentData()
        if not name or name == self._book.current:
            return
        remember(self._book, self._collect())
        self._book.current = str(name)
        self._show_current_song()

    def _new_song(self) -> None:
        name, ok = QInputDialog.getText(self, "New song", "Song name")
        title = name.strip()
        if not ok or not title:
            return
        remember(self._book, self._collect())
        add_song(self._book, title, self._collect())
        self._fill_songs()
        self._show_current_song()

    def _show_current_song(self) -> None:
        live = self._collect()
        settings = at_start_part(
            replace(settings_from_song(self._book), tuner=live.tuner, test_mode=live.test_mode)
        )
        self._song_guard = True
        self._load_widgets(settings)
        self._song_guard = False
        self.engine.release_notes()
        self._saved = settings
        try:
            self.engine.apply(settings)
        except Exception as exc:
            self.statusBar().showMessage(str(exc))
            self._sync_mode()
            self._show_song_title()
            return
        save_songbook(self._book)
        save_settings(settings)
        self._sync_mode()
        self._show_song_title()

    def _mode_clicked(self, mode_id: int) -> None:
        if mode_id == 0:
            if self._writer is not None:
                self._finish_recording()
            if self.engine.running:
                self.engine.stop()
            self._setting_changed()
            self._refresh()
            return
        if mode_id == 2 and self.test_mode.isChecked():
            self.test_mode.blockSignals(True)
            self.test_mode.setChecked(False)
            self.test_mode.blockSignals(False)
        self._setting_changed(sync=False)
        if not self.engine.running:
            try:
                self.engine.start()
            except Exception as exc:
                self.statusBar().showMessage(str(exc))
                self._sync_mode()
                self._setting_changed()
                self._refresh()
                return
        self._sync_mode()
        self._update_hints()
        self._refresh()

    def _populate_midi_inputs(self, select: str | None) -> None:
        self.midi_input.blockSignals(True)
        self.midi_input.clear()
        self.midi_input.addItem("Off", None)
        try:
            names = self.engine.midi_inputs()
        except Exception as exc:
            names = []
            self.pedal_label.setText(str(exc))
        for name in names:
            self.midi_input.addItem(name, name)
        if select:
            if self.midi_input.findData(select) < 0:
                self.midi_input.addItem(select, select)
            index = self.midi_input.findData(select)
        elif select is None:
            index = 0
            for row in range(self.midi_input.count()):
                if "Fireface" in self.midi_input.itemText(row):
                    index = row
                    break
        else:
            index = 0
        self.midi_input.setCurrentIndex(index if index >= 0 else 0)
        self.midi_input.blockSignals(False)

    def _show_mode(self, settings: Settings) -> None:
        mode = settings.active_mode if settings.active_mode in (1, 2, 3) else 2
        self._editor_mode = mode
        button = self._repeat_modes.button(mode)
        if button is not None:
            button.setChecked(True)
        for widget in (
            self.mode_repeat,
            self.mode_velocity,
            self.mode_channel,
            self.sequence_on,
            self.sequence_edit,
            self.part_drums,
        ):
            widget.blockSignals(True)
        index = self.mode_repeat.findData(getattr(settings, f"mode{mode}_octave"))
        self.mode_repeat.setCurrentIndex(index if index >= 0 else 0)
        self.mode_velocity.setValue(getattr(settings, f"mode{mode}_velocity"))
        self.mode_channel.setValue(getattr(settings, f"mode{mode}_channel"))
        self.sequence_on.setChecked(bool(getattr(settings, f"mode{mode}_sequence_on")))
        self.sequence_edit.setText(getattr(settings, f"mode{mode}_sequence"))
        self.part_drums.setChecked(bool(getattr(settings, f"mode{mode}_drums")))
        self._show_part(mode)
        self._show_sequence_editor()
        for widget in (
            self.mode_repeat,
            self.mode_velocity,
            self.mode_channel,
            self.sequence_on,
            self.sequence_edit,
            self.part_drums,
        ):
            widget.blockSignals(False)

    def _start_part_changed(self) -> None:
        if self._song_guard:
            return
        part = 1 if self.start_part.currentData() is None else int(self.start_part.currentData())
        if self.engine.settings.active_mode != part:
            self.engine.select_mode(part)
            self._show_mode(self.engine.settings)
        self._setting_changed()

    def _repeat_mode_clicked(self, mode_id: int) -> None:
        self.engine.select_mode(mode_id)
        self._show_mode(self.engine.settings)
        self._setting_changed()

    def _device_changed(self) -> None:
        self._device_touched = True
        output = self.output_combo.currentData()
        self._channels_for_current_device(0)
        self._outputs_for_current_device(0 if output is None else int(output))
        self._setting_changed()

    def _reload_devices(self) -> None:
        current = self.device_combo.currentData() or self._saved.device_name
        channel = self.channel_combo.currentData() or 0
        output = self.output_combo.currentData() or 0
        pedal = self.midi_input.currentData()
        self._populate_devices(None if current is None else str(current))
        self._channels_for_current_device(int(channel))
        self._outputs_for_current_device(int(output))
        self._populate_midi_inputs("" if pedal is None else str(pedal))
        self._setting_changed()

    def _setting_changed(self, sync: bool = True) -> None:
        settings = self._collect()
        self._update_hints()
        try:
            self.engine.apply(settings)
        except Exception as exc:
            self.statusBar().showMessage(str(exc))
            if sync:
                self._sync_mode()
            return
        self._persist(settings)
        if sync:
            self._sync_mode()

    def _apply_look(self) -> None:
        enabled = self.retro_look.isChecked()
        if getattr(self, "_look_on", None) == enabled:
            return
        self._look_on = enabled
        look.apply_look(enabled)
        # The styled bar is wider than the plain one. Park that extra width in the
        # gap beside the settings column, so the bar does not sit further left.
        self._settings_scroll.setMinimumWidth(340 + (look.SCROLL_SHIFT if enabled else 0))
        self._columns.setSpacing(16 - (look.SCROLL_SHIFT if enabled else 0))
        # Keep the group-box border clear of the bar. The wider retro bar otherwise
        # sits on that border, so the bar looks shifted left.
        self._settings_layout.setContentsMargins(0, 0, 12 if enabled else 0, 0)
        if enabled:
            for button in (self.mode_stop, self.mode_song, self.tuner):
                button.setStyleSheet(_RETRO_MODE)
            self.song_title.setStyleSheet(_RETRO_TITLE)
        else:
            self.mode_stop.setStyleSheet(_MODE_BUTTON % ("#4a5568", "#4a5568"))
            self.mode_song.setStyleSheet(_MODE_BUTTON % ("#1e7a4a", "#1e7a4a"))
            self.tuner.setStyleSheet(_MODE_BUTTON % ("#9a6412", "#9a6412"))
            self.song_title.setStyleSheet(_PLAIN_TITLE)
        for widget in (
            self.part_pedals,
            self.meter,
            self.kick_meter,
            self.snare_meter,
            self.kick_lamp,
            self.snare_lamp,
            self.steps,
            self.tuner_bar,
        ):
            widget.update()
        if hasattr(self, "plot"):
            self.plot.update()

    def _update_hints(self) -> None:
        settings = self._collect()
        self._apply_look()
        window = pitch_window(
            settings.lowest_note, settings.sample_rate, settings.hop_size, settings.tuner
        )
        ms = latency_ms(window, settings.sample_rate)
        if not self.engine.running:
            self.window_label.setText(
                f"Window {window} samples · first note after about {ms:.0f} ms"
            )
            self.mode_caption.setText("Stopped")
            stopped = look.DIM if look.retro() else "#4a5568"
            self.mode_caption.setStyleSheet(f"color: {stopped}; font-weight: 600;")
        elif settings.tuner:
            self.window_label.setText(f"Tuner listens down to B0 · about {ms:.0f} ms")
            self.mode_caption.setText("Muted · no MIDI")
            warn = look.WARN if look.retro() else "#9a6412"
            self.mode_caption.setStyleSheet(f"color: {warn}; font-weight: 600;")
        else:
            self.window_label.setText(
                f"Window {window} samples · first note after about {ms:.0f} ms"
            )
            self.mode_caption.setText("Active · MIDI on")
            active = look.FG if look.retro() else "#1e7a4a"
            self.mode_caption.setStyleSheet(f"color: {active}; font-weight: 600;")
        self.monitor_label.setText(f"{self.monitor.value()}%")
        semitones = settings.octave * 12
        self.octave_hint.setText(f"{semitones:+d} semitones")
        self.test_group.setVisible(self.show_test.isChecked())
        self.bend.setEnabled(settings.pitch_bend and not settings.test_mode and not settings.tuner)
        self.pitch_bend.setEnabled(not settings.test_mode and not settings.tuner)
        self.test_mode.setEnabled(not settings.tuner)
        self.end_drum.setEnabled(settings.test_mode and not settings.tuner)
        self.tuner_bar.setVisible(settings.tuner)
        self.drum_notes.setVisible(self.drums_convert.isChecked())

    def _show_plot(self, hops) -> None:
        high = None
        if self._file_samples is not None and hops:
            band = high_band_db(self._file_samples, self._file_rate, self.engine.settings.hop_size)
            if len(band) >= len(hops):
                high = band[: len(hops)]
        self.recording_box.setVisible(True)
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
            self.record_label.setText("Choose Song or Tuner, then record.")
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
        self.record_label.setText(f"Recording 0 s of {DEBUG_SECONDS}")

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

    def _show_clock(self) -> None:
        view = self.engine.clock_view()
        self.clock_label.setText(describe(view))
        if look.retro():
            color = look.FG if view.running and view.fresh else look.DIM
        else:
            color = "#1e7a4a" if view.running and view.fresh else "#4a5568"
        self.clock_label.setStyleSheet(f"color: {color}; font-weight: 600;")

    def _sync_mode(self) -> None:
        buttons = (self.mode_stop, self.mode_song, self.tuner)
        for button in buttons:
            button.blockSignals(True)
        if not self.engine.running:
            self.mode_stop.setChecked(True)
        elif self.engine.settings.tuner:
            self.tuner.setChecked(True)
        else:
            self.mode_song.setChecked(True)
        for button in buttons:
            button.blockSignals(False)
        listening = bool(self._devices) or self.engine.running
        self.mode_song.setEnabled(listening)
        self.tuner.setEnabled(listening)

    def _show_sequence_editor(self) -> None:
        self.sequence_edit.setVisible(self.sequence_on.isChecked())

    def _show_song_title(self) -> None:
        name = self._book.current or "—"
        self.song_title.setText(name)
        self.setWindowTitle(f"Bass Converter — {name}")

    def _show_part(self, part: int | None = None) -> None:
        if part not in (1, 2, 3):
            part = self.engine.settings.active_mode
        if part not in (1, 2, 3):
            part = 1
        self.part_pedals.set_part(part)

    def _part_chosen(self, part: int) -> None:
        if part == self.engine.settings.active_mode:
            return
        self._repeat_mode_clicked(part)

    def _show_midi_log(self) -> None:
        lines = tuple(self.engine.midi_log())
        if lines == self._midi_shown:
            return
        self._midi_shown = lines
        bar = self.midi_log.verticalScrollBar()
        follow = bar.maximum() == 0 or bar.value() >= bar.maximum() - 2
        kept = bar.value()
        self.midi_log.setPlainText("\n".join(lines))
        bar.setValue(bar.maximum() if follow else min(kept, bar.maximum()))

    def _preview_drum(self, which: str) -> None:
        self.engine.preview_drum(which)
        lamp = self.kick_lamp if which == "kick" else self.snare_lamp
        lamp.flash()

    def _refresh(self) -> None:
        self.engine.poll_previews()
        self._apply_patch_program()
        self._show_song_title()
        self._show_part()
        self._show_clock()
        self._show_sequence_editor()
        status = self.engine.sequence_status()
        self.sequence_label.setVisible(bool(status))
        self.sequence_label.setText(status)
        names, lit = self.engine.sequence_steps()
        self.steps.set_steps(names, lit)
        self.steps.setVisible(bool(names))
        if self.midi_monitor.isChecked():
            self._show_midi_log()
        snap = self.engine.snapshot()
        now = time.monotonic()
        if snap.peak >= 0.98:
            self._clip_until = now + 0.6
        clipping = now < self._clip_until
        shown_db = snap.rms_db if snap.running else -120.0
        self.meter.set_level(shown_db, clipping and snap.running)
        drums = self.engine.settings.sends_drums
        self.drum_lamps.setVisible(drums)
        self.part_drums.setVisible(drums)
        self.drum_notes.setVisible(drums)
        self.kick_lamp.set_state(snap.kick_lamp if snap.running and drums else "off")
        self.snare_lamp.set_state(snap.snare_lamp if snap.running and drums else "off")
        floor = -120.0
        self.kick_meter.set_reading(snap.kick_meter if snap.running else floor, self.kick_level.value())
        self.snare_meter.set_reading(snap.snare_meter if snap.running else floor, self.snare_level.value())
        if snap.running:
            self.level_label.setText(f"{snap.rms_db:5.1f} dB")
        else:
            self.level_label.setText("— dB")

        tuning = snap.running and self.engine.settings.tuner
        heard_name = ""
        heard_cents = None
        if snap.heard_midi > 0 and snap.confidence >= self.engine.settings.confidence:
            if snap.rms_db >= self.engine.settings.silence_db:
                heard_name = note_name(quantize_midi(snap.heard_midi))
                heard_cents = cents_off(snap.heard_midi)
        self.tuner_bar.set_cents(heard_cents if tuning else None)

        if tuning:
            self.note_label.setText(heard_name or "—")
            if heard_name:
                hz = midi_to_hz(snap.heard_midi)
                self.detail_label.setText(f"{hz:.1f} Hz\nno MIDI")
            else:
                self.detail_label.setText("Play a note\nno MIDI")
        elif snap.running and self.engine.settings.test_mode:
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

        program = self.engine.last_program
        pedal = "Last program —" if program is None else f"Last program {program}"
        if self.engine.pedal_error:
            pedal = f"{pedal}\n{self.engine.pedal_error}"
        self.pedal_label.setText(pedal)
        if self.engine.settings.active_mode != self._editor_mode:
            self._show_mode(self.engine.settings)
            self._persist(self.engine.settings)

        if snap.error:
            message = snap.error
        elif self.engine.midi_error:
            message = self.engine.midi_error
        elif snap.status:
            message = snap.status
        elif snap.running and self.engine.settings.tuner:
            message = "Tuner · bass input only · no MIDI"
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
