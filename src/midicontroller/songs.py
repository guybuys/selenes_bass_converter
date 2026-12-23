import json
from dataclasses import dataclass, field
from pathlib import Path

from midicontroller.settings import Settings, load_settings, settings_from_dict, settings_path

DEFAULT_SONG = "Let's dance it all away"
EMPTY_SONG = "Empty"
OSMOSIS_SEQUENCE = "D2 E2 A2 F2 D2 E2 A2 A2"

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
    "quantize",
    "song_pc",
    "sends_midi",
    "sends_drums",
    "kick_note",
    "snare_note",
    "midi_channel",
    "velocity",
    "end_drum",
    "active_mode",
    "start_mode",
    "mode1_octave",
    "mode1_velocity",
    "mode1_channel",
    "mode2_octave",
    "mode2_velocity",
    "mode2_channel",
    "mode3_octave",
    "mode3_velocity",
    "mode3_channel",
    "mode1_sequence",
    "mode2_sequence",
    "mode3_sequence",
    "mode1_sequence_on",
    "mode2_sequence_on",
    "mode3_sequence_on",
    "mode1_drums",
    "mode2_drums",
    "mode3_drums",
)


@dataclass
class Songbook:
    current: str = DEFAULT_SONG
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
    idle_cue: int = 2
    idle_song: str = EMPTY_SONG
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
            "kick_channel": book.kick_channel,
            "kick_db": book.kick_db,
            "snare_channel": book.snare_channel,
            "snare_db": book.snare_db,
            "monitor_volume": book.monitor_volume,
            "monitor_output": book.monitor_output,
            "midi_input_name": book.midi_input_name,
            "mode1_pc": book.mode1_pc,
            "mode2_pc": book.mode2_pc,
            "mode3_pc": book.mode3_pc,
            "show_test": book.show_test,
            "retro_look": book.retro_look,
            "steampunk": book.steampunk,
            "idle_cue": book.idle_cue,
            "tuner": False,
            "test_mode": False,
        }
    )


def remember(book: Songbook, settings: Settings) -> None:
    name = book.current.strip() or DEFAULT_SONG
    book.current = name
    book.device_name = settings.device_name
    book.input_channel = settings.input_channel
    book.kick_channel = settings.kick_channel
    book.kick_db = settings.kick_db
    book.snare_channel = settings.snare_channel
    book.snare_db = settings.snare_db
    book.monitor_volume = settings.monitor_volume
    book.monitor_output = settings.monitor_output
    book.midi_input_name = settings.midi_input_name
    book.mode1_pc = settings.mode1_pc
    book.mode2_pc = settings.mode2_pc
    book.mode3_pc = settings.mode3_pc
    book.show_test = settings.show_test
    book.retro_look = settings.retro_look
    book.steampunk = settings.steampunk
    book.idle_cue = settings.idle_cue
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
    book.kick_channel = settings.kick_channel
    book.kick_db = settings.kick_db
    book.snare_channel = settings.snare_channel
    book.snare_db = settings.snare_db
    book.monitor_volume = settings.monitor_volume
    book.monitor_output = settings.monitor_output
    book.midi_input_name = settings.midi_input_name
    book.mode1_pc = settings.mode1_pc
    book.mode2_pc = settings.mode2_pc
    book.mode3_pc = settings.mode3_pc
    book.show_test = settings.show_test
    book.retro_look = settings.retro_look
    book.steampunk = settings.steampunk
    book.idle_cue = settings.idle_cue
    return title


def song_for_program(book: Songbook, program: int) -> str | None:
    """Song selected by a program change from MainStage.

    The foot controller never reaches this. A number owned by one song
    selects that song. Every other number selects the empty patch.
    A number used by two songs is left alone.
    """
    if program <= 0:
        return None
    matches = [
        name
        for name, song in book.songs.items()
        if name != book.idle_song and int(song.get("song_pc") or 0) == program
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        return None
    if book.idle_song in book.songs:
        return book.idle_song
    return None


def _with_idle(book: Songbook) -> Songbook:
    if book.idle_song in book.songs:
        book.songs[book.idle_song]["sends_midi"] = False
        book.songs[book.idle_song]["song_pc"] = 0
        return book
    book.songs[EMPTY_SONG] = musical_dict(Settings(sends_midi=False, quantize="off", repeat_octave=False))
    book.idle_song = EMPTY_SONG
    return book


def load_songbook(directory: Path | None = None) -> Songbook:
    folder = directory or settings_path().parent
    file = folder / "songs.json"
    if file.exists():
        try:
            return _with_idle(_from_json(json.loads(file.read_text(encoding="utf-8"))))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass
    legacy = folder / "settings.json"
    if legacy.exists():
        settings = load_settings(legacy)
        book = Songbook(
            current=DEFAULT_SONG,
            device_name=settings.device_name,
            input_channel=settings.input_channel,
            kick_channel=settings.kick_channel,
            kick_db=settings.kick_db,
            snare_channel=settings.snare_channel,
            snare_db=settings.snare_db,
            monitor_volume=settings.monitor_volume,
            monitor_output=settings.monitor_output,
            midi_input_name=settings.midi_input_name,
            mode1_pc=settings.mode1_pc,
            mode2_pc=settings.mode2_pc,
            mode3_pc=settings.mode3_pc,
            show_test=settings.show_test,
            retro_look=settings.retro_look,
            steampunk=settings.steampunk,
            idle_cue=settings.idle_cue,
            songs={DEFAULT_SONG: musical_dict(settings)},
        )
        return _with_idle(book)
    fresh = Settings()
    return _with_idle(
        Songbook(
            songs={
                DEFAULT_SONG: musical_dict(fresh),
                EMPTY_SONG: musical_dict(Settings(sends_midi=False, quantize="off", repeat_octave=False)),
            }
        )
    )


def save_songbook(book: Songbook, directory: Path | None = None) -> None:
    folder = directory or settings_path().parent
    folder.mkdir(parents=True, exist_ok=True)
    payload = {
        "current": book.current,
        "device_name": book.device_name,
        "input_channel": book.input_channel,
        "kick_channel": book.kick_channel,
        "kick_db": book.kick_db,
        "snare_channel": book.snare_channel,
        "snare_db": book.snare_db,
        "monitor_volume": book.monitor_volume,
        "monitor_output": book.monitor_output,
        "midi_input_name": book.midi_input_name,
        "mode1_pc": book.mode1_pc,
        "mode2_pc": book.mode2_pc,
        "mode3_pc": book.mode3_pc,
        "show_test": book.show_test,
        "retro_look": book.retro_look,
        "steampunk": book.steampunk,
        "idle_cue": book.idle_cue,
        "idle_song": book.idle_song,
        "songs": book.songs,
    }
    (folder / "songs.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _level_db(raw) -> float:
    if raw is None or raw == "":
        return -18.0
    return min(0.0, max(-60.0, float(raw)))


def _pc(data: dict, key: str, legacy: str) -> int:
    raw = data.get(key) if key in data else data.get(legacy) if legacy else 0
    return min(128, max(0, int(raw or 0)))


def _upgrade_song(song: dict, book: dict, title: str = "") -> dict:
    if "mode1_octave" not in song:
        channel = int(song.get("midi_channel") or 1)
        velocity = int(song.get("velocity") or 100)
        active = 1 if int(book.get("repeat_from") or 2) == 3 else 2
        octaves = {1: "third", 2: "second", 3: "off"}
        if not bool(song.get("repeat_octave", True)):
            octaves[active] = "off"
        song = dict(song)
        song.update(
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
    return _with_osmosis_sequence(song, title)


def _with_osmosis_sequence(song: dict, title: str) -> dict:
    """Osmosis part 1 carries the written bass line the first time it is seen."""
    if title.casefold() != "osmosis" or "mode1_sequence" in song:
        return song
    song = dict(song)
    song["mode1_sequence"] = OSMOSIS_SEQUENCE
    song["quantize"] = "two"
    song["active_mode"] = 1
    return song


def _cue_number(raw) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 2
    return min(999, max(0, value))


def _idle_cue(data: dict, songs: dict[str, dict]) -> int:
    """One rest cue for the lights. Older files stored it on each song."""
    if "idle_cue" in data:
        return _cue_number(data.get("idle_cue"))
    found = [_cue_number(song.get("idle_cue")) for song in songs.values() if "idle_cue" in song]
    changed = [value for value in found if value != 2]
    if changed:
        return changed[0]
    if found:
        return found[0]
    return 2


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
    idle_cue = _idle_cue(data, cleaned)
    for song in cleaned.values():
        song.pop("idle_cue", None)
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
        kick_channel=int(data.get("kick_channel") or 0),
        kick_db=_level_db(data.get("kick_db")),
        snare_channel=int(data.get("snare_channel") or 0),
        snare_db=_level_db(data.get("snare_db")),
        monitor_volume=min(1.0, max(0.0, float(data.get("monitor_volume") or 0.0))),
        monitor_output=max(0, int(data.get("monitor_output") or 0)),
        midi_input_name=_midi_input_from_json(data),
        mode1_pc=_pc(data, "mode1_pc", "prechorus_pc"),
        mode2_pc=_pc(data, "mode2_pc", "chorus_pc"),
        mode3_pc=_pc(data, "mode3_pc", ""),
        show_test=bool(data.get("show_test") or False),
        retro_look=bool(data.get("retro_look") or False),
        steampunk=bool(data.get("steampunk") or False),
        idle_cue=idle_cue,
        idle_song=str(data.get("idle_song") or EMPTY_SONG),
        songs={title: _upgrade_song(song, data, title) for title, song in cleaned.items()},
    )
