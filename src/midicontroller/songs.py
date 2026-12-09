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
)


@dataclass
class Songbook:
    current: str = DEFAULT_SONG
    device_name: str | None = None
    input_channel: int = 0
    monitor_volume: float = 0.0
    monitor_output: int = 0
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
        "songs": book.songs,
    }
    (folder / "songs.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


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
        songs=cleaned,
    )
