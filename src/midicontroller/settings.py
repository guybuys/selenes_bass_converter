import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from midicontroller.notes import clean_sequence

LOWEST_NOTE_CHOICES = (
    (28, "E1"),
    (33, "A1"),
    (38, "D2"),
    (40, "E2"),
    (45, "A2"),
    (50, "D3"),
    (52, "E3"),
)


@dataclass(frozen=True)
class Settings:
    device_name: str | None = None
    input_channel: int = 0
    kick_channel: int = 0
    kick_db: float = -18.0
    snare_channel: int = 0
    snare_db: float = -18.0
    monitor_volume: float = 0.0
    monitor_output: int = 0
    midi_input_name: str | None = None
    mode1_pc: int = 0
    mode2_pc: int = 0
    mode3_pc: int = 0
    show_test: bool = False
    retro_look: bool = False
    steampunk: bool = False
    active_mode: int = 2
    start_mode: int = 1
    mode1_octave: str = "third"
    mode1_velocity: int = 100
    mode1_channel: int = 1
    mode2_octave: str = "second"
    mode2_velocity: int = 100
    mode2_channel: int = 1
    mode3_octave: str = "off"
    mode3_velocity: int = 100
    mode3_channel: int = 1
    mode1_sequence: str = ""
    mode2_sequence: str = ""
    mode3_sequence: str = ""
    mode1_sequence_on: bool = False
    mode2_sequence_on: bool = False
    mode3_sequence_on: bool = False
    mode1_drums: bool = False
    mode2_drums: bool = False
    mode3_drums: bool = False
    sequence: str = ""
    sequence_on: bool = False
    drums_forward: bool = False
    repeat_from: int = 2
    sample_rate: int = 48000
    hop_size: int = 256
    octave: int = 0
    repeat_octave: bool = True
    lowest_note: int = 40
    silence_db: float = -50.0
    attack_db: float = 6.0
    confidence: float = 0.75
    pitch_bend: bool = False
    bend_semitones: int = 2
    quantize: str = "off"
    song_pc: int = 0
    sends_midi: bool = True
    sends_drums: bool = False
    idle_cue: int = 2
    kick_note: int = 36
    snare_note: int = 38
    test_mode: bool = False
    tuner: bool = False
    end_drum: str = "snare"
    midi_channel: int = 1
    velocity: int = 100
    attack_hops: int = 4
    release_hops: int = 8


def settings_path() -> Path:
    return Path.home() / "Library" / "Application Support" / "MidiController" / "settings.json"


def _midi_input(name) -> str | None:
    if name is None:
        return None
    if isinstance(name, str) and name.strip():
        return name
    return ""


def _clamp(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


def at_start_part(settings: Settings) -> Settings:
    """Open the song on its start part. A pedal can leave that until the next song."""
    part = settings.start_mode if settings.start_mode in (1, 2, 3) else 1
    if part == settings.active_mode:
        return resolve_mode(settings)
    return resolve_mode(replace(settings, active_mode=part))


def resolve_mode(settings: Settings) -> Settings:
    """Copy the active mode onto the fields the voice and MIDI port already use."""
    settings = _clamp_modes(settings)
    octave = getattr(settings, f"mode{settings.active_mode}_octave")
    repeat, first = {"off": (False, 2), "third": (True, 3), "second": (True, 2)}[octave]
    sequence = clean_sequence(getattr(settings, f"mode{settings.active_mode}_sequence"))
    sequence_on = bool(getattr(settings, f"mode{settings.active_mode}_sequence_on"))
    drums_forward = bool(getattr(settings, f"mode{settings.active_mode}_drums"))
    return replace(
        settings,
        repeat_octave=repeat,
        repeat_from=first,
        velocity=int(getattr(settings, f"mode{settings.active_mode}_velocity")),
        midi_channel=int(getattr(settings, f"mode{settings.active_mode}_channel")),
        sequence=sequence,
        sequence_on=sequence_on,
        drums_forward=drums_forward,
    )


def _clamp_modes(settings: Settings) -> Settings:
    values = {"active_mode": settings.active_mode if settings.active_mode in (1, 2, 3) else 2}
    for mode in (1, 2, 3):
        octave = getattr(settings, f"mode{mode}_octave")
        values[f"mode{mode}_octave"] = octave if octave in {"off", "third", "second"} else "second"
        values[f"mode{mode}_velocity"] = int(_clamp(getattr(settings, f"mode{mode}_velocity"), 1, 127))
        values[f"mode{mode}_channel"] = int(_clamp(getattr(settings, f"mode{mode}_channel"), 1, 16))
        values[f"mode{mode}_pc"] = int(_clamp(getattr(settings, f"mode{mode}_pc"), 0, 128))
    return replace(settings, **values)


def _legacy_modes(data: dict, settings: Settings) -> Settings:
    """Old files had one channel, one velocity, and two section pedals."""
    if "mode1_octave" in data:
        return settings
    active = 1 if int(data.get("repeat_from") or 2) == 3 else 2
    octaves = {1: "third", 2: "second", 3: "off"}
    if not settings.repeat_octave:
        octaves[active] = "off"
    values = {
        "active_mode": active,
        "mode1_octave": octaves[1],
        "mode2_octave": octaves[2],
        "mode3_octave": octaves[3],
        "mode1_velocity": settings.velocity,
        "mode2_velocity": settings.velocity,
        "mode3_velocity": settings.velocity,
        "mode1_channel": settings.midi_channel,
        "mode2_channel": settings.midi_channel,
        "mode3_channel": settings.midi_channel,
    }
    if "mode1_pc" not in data:
        values["mode1_pc"] = int(_clamp(data.get("prechorus_pc") or 0, 0, 128))
        values["mode2_pc"] = int(_clamp(data.get("chorus_pc") or 0, 0, 128))
    return replace(settings, **values)


def settings_from_dict(data: dict) -> Settings:
    known = {field: value for field, value in data.items() if field in Settings.__dataclass_fields__}
    settings = _legacy_modes(data, Settings(**{**asdict(Settings()), **known}))
    lowest = settings.lowest_note
    if lowest not in {note for note, _name in LOWEST_NOTE_CHOICES}:
        lowest = 40
    return resolve_mode(Settings(
        device_name=settings.device_name or None,
        input_channel=max(0, int(settings.input_channel)),
        kick_channel=max(0, int(settings.kick_channel)),
        kick_db=_clamp(float(settings.kick_db), -60.0, 0.0),
        snare_channel=max(0, int(settings.snare_channel)),
        snare_db=_clamp(float(settings.snare_db), -60.0, 0.0),
        monitor_volume=_clamp(float(settings.monitor_volume), 0.0, 1.0),
        monitor_output=max(0, int(settings.monitor_output)),
        midi_input_name=_midi_input(settings.midi_input_name),
        mode1_pc=int(_clamp(settings.mode1_pc, 0, 128)),
        mode2_pc=int(_clamp(settings.mode2_pc, 0, 128)),
        mode3_pc=int(_clamp(settings.mode3_pc, 0, 128)),
        show_test=bool(settings.show_test),
        retro_look=bool(settings.retro_look),
        steampunk=bool(settings.steampunk),
        active_mode=settings.active_mode if settings.active_mode in (1, 2, 3) else 2,
        start_mode=settings.start_mode if settings.start_mode in (1, 2, 3) else 1,
        mode1_octave=settings.mode1_octave if settings.mode1_octave in {"off", "third", "second"} else "second",
        mode1_velocity=int(_clamp(settings.mode1_velocity, 1, 127)),
        mode1_channel=int(_clamp(settings.mode1_channel, 1, 16)),
        mode2_octave=settings.mode2_octave if settings.mode2_octave in {"off", "third", "second"} else "second",
        mode2_velocity=int(_clamp(settings.mode2_velocity, 1, 127)),
        mode2_channel=int(_clamp(settings.mode2_channel, 1, 16)),
        mode3_octave=settings.mode3_octave if settings.mode3_octave in {"off", "third", "second"} else "second",
        mode3_velocity=int(_clamp(settings.mode3_velocity, 1, 127)),
        mode3_channel=int(_clamp(settings.mode3_channel, 1, 16)),
        mode1_sequence=clean_sequence(settings.mode1_sequence),
        mode2_sequence=clean_sequence(settings.mode2_sequence),
        mode3_sequence=clean_sequence(settings.mode3_sequence),
        mode1_sequence_on=bool(settings.mode1_sequence_on),
        mode2_sequence_on=bool(settings.mode2_sequence_on),
        mode3_sequence_on=bool(settings.mode3_sequence_on),
        mode1_drums=bool(settings.mode1_drums),
        mode2_drums=bool(settings.mode2_drums),
        mode3_drums=bool(settings.mode3_drums),
        repeat_from=3 if int(settings.repeat_from) == 3 else 2,
        sample_rate=48000,
        hop_size=256,
        octave=int(_clamp(settings.octave, -2, 2)),
        repeat_octave=bool(settings.repeat_octave),
        lowest_note=lowest,
        silence_db=_clamp(float(settings.silence_db), -90.0, -20.0),
        attack_db=_clamp(float(settings.attack_db), 3.0, 18.0),
        confidence=_clamp(float(settings.confidence), 0.05, 0.99),
        pitch_bend=bool(settings.pitch_bend),
        bend_semitones=int(_clamp(settings.bend_semitones, 1, 12)),
        quantize=settings.quantize if settings.quantize in {"off", "beat", "two", "bar"} else "off",
        song_pc=int(_clamp(settings.song_pc, 0, 128)),
        sends_midi=bool(settings.sends_midi),
        sends_drums=bool(settings.sends_drums),
        idle_cue=int(_clamp(settings.idle_cue, 0, 999)),
        kick_note=int(_clamp(settings.kick_note, 0, 127)),
        snare_note=int(_clamp(settings.snare_note, 0, 127)),
        test_mode=bool(settings.test_mode),
        tuner=bool(settings.tuner),
        end_drum=settings.end_drum if settings.end_drum in ("snare", "hat") else "snare",
        midi_channel=int(_clamp(settings.midi_channel, 1, 16)),
        velocity=int(_clamp(settings.velocity, 1, 127)),
        # Not shown in the window. Old saved files used shorter values that retriggered.
        attack_hops=4,
        release_hops=8,
    ))


def load_settings(path: Path | None = None) -> Settings:
    file = path or settings_path()
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return Settings()
    if not isinstance(data, dict):
        return Settings()
    try:
        return settings_from_dict(data)
    except (TypeError, ValueError):
        return Settings()


def save_settings(settings: Settings, path: Path | None = None) -> None:
    file = path or settings_path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(asdict(settings), indent=2) + "\n", encoding="utf-8")
