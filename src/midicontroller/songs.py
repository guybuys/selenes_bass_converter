import json
from dataclasses import dataclass, field
from pathlib import Path

from midicontroller.settings import Settings, load_settings, settings_from_dict, settings_path

DEFAULT_SONG = "Let's dance it all away"

# Musical choices that belong to one song. The audio device stays with the machine.
SONG_FIELDS = (
    "octave",
    "repeat_octave",
    "lowest_note",
    "silence_db",
    "attack_db",
    "confidence",
    "pitch_bend",
    "bend_semitones",
    "midi_channel",
    "velocity",
    "end_drum",
    "active_mode",
    "mode1_octave",
    "mode1_velocity",
    "mode1_channel",
    "mode2_octave",
    "mode2_velocity",
    "mode2_channel",
    "mode3_octave",
    "mode3_velocity",
    "mode3_channel",
)


@dataclass
class Songbook:
    current: str = DEFAULT_SONG
    device_name: str | None = None
    input_channel: int = 0
    monitor_volume: float = 0.0
    monitor_output: int = 0
    midi_input_name: str | None = None
    mode1_pc: int = 0
    mode2_pc: int = 0
    mode3_pc: int = 0
    songs: dict[str, dict] = field(default_factory=dict)

    def names(self) -> list[str]:
        ordered = list(self.songs)
        if self.current in ordered:
            ordered.remove(self.current)
            return [self.current, *ordered]
        return ordered


def songs_path() -> Path:
    return settings_path().parent / "songs.json"


def musical_dict(settings: Settings) -> dict:
    return {key: getattr(settings, key) for key in SONG_FIELDS}


def settings_from_song(book: Songbook) -> Settings:
    song = book.songs.get(book.current) or musical_dict(Settings())
    return settings_from_dict(
        {
            **song,
            "device_name": book.device_name,
            "input_channel": book.input_channel,
            "monitor_volume": book.monitor_volume,
            "monitor_output": book.monitor_output,
            "midi_input_name": book.midi_input_name,
            "mode1_pc": book.mode1_pc,
            "mode2_pc": book.mode2_pc,
            "mode3_pc": book.mode3_pc,
            "tuner": False,
            "test_mode": False,
        }
    )


def remember(book: Songbook, settings: Settings) -> None:
    name = book.current.strip() or DEFAULT_SONG
    book.current = name
    book.device_name = settings.device_name
    book.input_channel = settings.input_channel
    book.monitor_volume = settings.monitor_volume
    book.monitor_output = settings.monitor_output
    book.midi_input_name = settings.midi_input_name
    book.mode1_pc = settings.mode1_pc
    book.mode2_pc = settings.mode2_pc
    book.mode3_pc = settings.mode3_pc
    book.songs[name] = musical_dict(settings)


def add_song(book: Songbook, name: str, settings: Settings) -> str:
    title = name.strip()
    if not title:
        return book.current
    if title not in book.songs:
        book.songs[title] = musical_dict(settings)
    book.current = title
    book.device_name = settings.device_name
    book.input_channel = settings.input_channel
    book.monitor_volume = settings.monitor_volume
    book.monitor_output = settings.monitor_output
    book.midi_input_name = settings.midi_input_name
    book.mode1_pc = settings.mode1_pc
    book.mode2_pc = settings.mode2_pc
    book.mode3_pc = settings.mode3_pc
    return title


def load_songbook(directory: Path | None = None) -> Songbook:
    folder = directory or settings_path().parent
    file = folder / "songs.json"
    if file.exists():
        try:
            return _from_json(json.loads(file.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass
    legacy = folder / "settings.json"
    if legacy.exists():
        settings = load_settings(legacy)
        book = Songbook(
            current=DEFAULT_SONG,
            device_name=settings.device_name,
            input_channel=settings.input_channel,
            monitor_volume=settings.monitor_volume,
            monitor_output=settings.monitor_output,
            midi_input_name=settings.midi_input_name,
            mode1_pc=settings.mode1_pc,
            mode2_pc=settings.mode2_pc,
            mode3_pc=settings.mode3_pc,
            songs={DEFAULT_SONG: musical_dict(settings)},
        )
        return book
    fresh = Settings()
    return Songbook(songs={DEFAULT_SONG: musical_dict(fresh)})


def save_songbook(book: Songbook, directory: Path | None = None) -> None:
    folder = directory or settings_path().parent
    folder.mkdir(parents=True, exist_ok=True)
    payload = {
        "current": book.current,
        "device_name": book.device_name,
        "input_channel": book.input_channel,
        "monitor_volume": book.monitor_volume,
        "monitor_output": book.monitor_output,
        "midi_input_name": book.midi_input_name,
        "mode1_pc": book.mode1_pc,
        "mode2_pc": book.mode2_pc,
        "mode3_pc": book.mode3_pc,
        "songs": book.songs,
    }
    (folder / "songs.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _pc(data: dict, key: str, legacy: str) -> int:
    raw = data.get(key) if key in data else data.get(legacy) if legacy else 0
    return min(128, max(0, int(raw or 0)))


def _upgrade_song(song: dict, book: dict) -> dict:
    if "mode1_octave" in song:
        return song
    channel = int(song.get("midi_channel") or 1)
    velocity = int(song.get("velocity") or 100)
    active = 1 if int(book.get("repeat_from") or 2) == 3 else 2
    octaves = {1: "third", 2: "second", 3: "off"}
    if not bool(song.get("repeat_octave", True)):
        octaves[active] = "off"
    upgraded = dict(song)
    upgraded.update(
        {
            "active_mode": active,
            "mode1_octave": octaves[1],
            "mode1_velocity": velocity,
            "mode1_channel": channel,
            "mode2_octave": octaves[2],
            "mode2_velocity": velocity,
            "mode2_channel": channel,
            "mode3_octave": octaves[3],
            "mode3_velocity": velocity,
            "mode3_channel": channel,
        }
    )
    return upgraded


def _midi_input_from_json(data: dict) -> str | None:
    if "midi_input_name" not in data:
        return None
    raw = data.get("midi_input_name")
    return str(raw) if raw else ""


def _from_json(data: dict) -> Songbook:
    if not isinstance(data, dict):
        raise ValueError("songs file is not an object")
    songs = data.get("songs")
    if not isinstance(songs, dict) or not songs:
        raise ValueError("songs file has no songs")
    cleaned: dict[str, dict] = {}
    for name, song in songs.items():
        title = str(name).strip()
        if title and isinstance(song, dict):
            cleaned[title] = song
    if not cleaned:
        raise ValueError("songs file has no songs")
    current = str(data.get("current") or "").strip()
    if current not in cleaned:
        current = next(iter(cleaned))
    device = data.get("device_name")
    return Songbook(
        current=current,
        device_name=None if not device else str(device),
        input_channel=int(data.get("input_channel") or 0),
        monitor_volume=min(1.0, max(0.0, float(data.get("monitor_volume") or 0.0))),
        monitor_output=max(0, int(data.get("monitor_output") or 0)),
        midi_input_name=_midi_input_from_json(data),
        mode1_pc=_pc(data, "mode1_pc", "prechorus_pc"),
        mode2_pc=_pc(data, "mode2_pc", "chorus_pc"),
        mode3_pc=_pc(data, "mode3_pc", ""),
        songs={title: _upgrade_song(song, data) for title, song in cleaned.items()},
    )
