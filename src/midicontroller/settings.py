import json
from dataclasses import asdict, dataclass
from pathlib import Path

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
    monitor_volume: float = 0.0
    monitor_output: int = 0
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
    test_mode: bool = False
    tuner: bool = False
    end_drum: str = "snare"
    midi_channel: int = 1
    velocity: int = 100
    attack_hops: int = 4
    release_hops: int = 8


def settings_path() -> Path:
    return Path.home() / "Library" / "Application Support" / "MidiController" / "settings.json"


def _clamp(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


def settings_from_dict(data: dict) -> Settings:
    known = {field: value for field, value in data.items() if field in Settings.__dataclass_fields__}
    settings = Settings(**{**asdict(Settings()), **known})
    lowest = settings.lowest_note
    if lowest not in {note for note, _name in LOWEST_NOTE_CHOICES}:
        lowest = 40
    return Settings(
        device_name=settings.device_name or None,
        input_channel=max(0, int(settings.input_channel)),
        monitor_volume=_clamp(float(settings.monitor_volume), 0.0, 1.0),
        monitor_output=max(0, int(settings.monitor_output)),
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
        test_mode=bool(settings.test_mode),
        tuner=bool(settings.tuner),
        end_drum=settings.end_drum if settings.end_drum in ("snare", "hat") else "snare",
        midi_channel=int(_clamp(settings.midi_channel, 1, 16)),
        velocity=int(_clamp(settings.velocity, 1, 127)),
        # Not shown in the window. Old saved files used shorter values that retriggered.
        attack_hops=4,
        release_hops=8,
    )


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
