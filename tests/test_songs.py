import json
import tempfile
import unittest
from pathlib import Path

from midicontroller.settings import Settings, save_settings
from midicontroller.songs import (
    DEFAULT_SONG,
    add_song,
    load_songbook,
    remember,
    save_songbook,
    settings_from_song,
)


class SongbookTests(unittest.TestCase):
    def test_a_legacy_settings_file_becomes_the_current_song(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            save_settings(Settings(lowest_note=33, silence_db=-40, device_name="Fireface UC"), root / "settings.json")
            book = load_songbook(root)
        self.assertEqual(book.current, DEFAULT_SONG)
        self.assertEqual(book.device_name, "Fireface UC")
        self.assertEqual(settings_from_song(book).lowest_note, 33)
        self.assertEqual(settings_from_song(book).silence_db, -40)
        self.assertFalse(settings_from_song(book).tuner)

    def test_songs_keep_their_own_lowest_note(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            book = load_songbook(Path(folder))
        remember(book, Settings(lowest_note=33, silence_db=-40))
        add_song(book, "Other", Settings(lowest_note=40, silence_db=-50))
        self.assertEqual(book.current, "Other")
        self.assertEqual(settings_from_song(book).lowest_note, 40)
        book.current = DEFAULT_SONG
        self.assertEqual(settings_from_song(book).lowest_note, 33)

    def test_monitor_volume_stays_with_the_machine(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            book = load_songbook(root)
            remember(book, Settings(lowest_note=33, monitor_volume=0.4, monitor_output=3))
            add_song(book, "Other", Settings(lowest_note=40, monitor_volume=0.4, monitor_output=3))
            save_songbook(book, root)
            loaded = load_songbook(root)
        self.assertEqual(loaded.monitor_volume, 0.4)
        self.assertEqual(loaded.monitor_output, 3)
        self.assertEqual(settings_from_song(loaded).monitor_output, 3)
        loaded.current = DEFAULT_SONG
        self.assertEqual(settings_from_song(loaded).lowest_note, 33)
        self.assertEqual(settings_from_song(loaded).monitor_volume, 0.4)
        self.assertEqual(settings_from_song(loaded).monitor_output, 3)

    def test_pedal_numbers_stay_with_the_machine(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            book = load_songbook(root)
            remember(
                book,
                Settings(
                    mode1_pc=4,
                    mode2_pc=9,
                    mode3_pc=11,
                    active_mode=1,
                    mode2_velocity=120,
                    mode2_channel=5,
                    midi_input_name="Fireface UC",
                ),
            )
            add_song(
                book,
                "Other",
                Settings(
                    active_mode=2,
                    mode2_velocity=80,
                    lowest_note=40,
                    mode1_pc=4,
                    mode2_pc=9,
                    mode3_pc=11,
                    midi_input_name="Fireface UC",
                ),
            )
            save_songbook(book, root)
            loaded = load_songbook(root)
        self.assertEqual(loaded.mode1_pc, 4)
        self.assertEqual(loaded.mode2_pc, 9)
        self.assertEqual(loaded.mode3_pc, 11)
        current = settings_from_song(loaded)
        self.assertEqual(current.midi_input_name, "Fireface UC")
        self.assertEqual(current.active_mode, 2)
        self.assertEqual(current.velocity, 80)
        loaded.current = DEFAULT_SONG
        first = settings_from_song(loaded)
        self.assertEqual(first.active_mode, 1)
        self.assertEqual(first.mode2_velocity, 120)
        self.assertEqual(first.mode2_channel, 5)
        self.assertEqual(first.mode1_pc, 4)

    def test_roundtrip_keeps_the_current_song(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            book = load_songbook(root)
            add_song(book, "Other", Settings(lowest_note=45))
            save_songbook(book, root)
            loaded = load_songbook(root)
        self.assertEqual(loaded.current, "Other")
        self.assertEqual(settings_from_song(loaded).lowest_note, 45)
        self.assertIn(DEFAULT_SONG, loaded.songs)

    def test_old_section_pedals_become_modes(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            payload = {
                "current": DEFAULT_SONG,
                "prechorus_pc": 6,
                "chorus_pc": 7,
                "repeat_from": 3,
                "songs": {
                    DEFAULT_SONG: {
                        "repeat_octave": True,
                        "midi_channel": 1,
                        "velocity": 100,
                        "lowest_note": 33,
                    }
                },
            }
            (root / "songs.json").write_text(json.dumps(payload), encoding="utf-8")
            book = load_songbook(root)
        self.assertEqual(book.mode1_pc, 6)
        self.assertEqual(book.mode2_pc, 7)
        self.assertEqual(book.mode3_pc, 0)
        settings = settings_from_song(book)
        self.assertEqual(settings.active_mode, 1)
        self.assertEqual(settings.mode1_octave, "third")
        self.assertEqual(settings.mode2_octave, "second")
        self.assertEqual(settings.mode3_octave, "off")
        self.assertEqual(settings.repeat_from, 3)

    def test_a_blank_name_does_not_replace_the_song(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            book = load_songbook(Path(folder))
        self.assertEqual(add_song(book, "   ", Settings()), DEFAULT_SONG)

    def test_corrupt_songs_file_falls_back_to_legacy_settings(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "songs.json").write_text("{", encoding="utf-8")
            save_settings(Settings(lowest_note=33), root / "settings.json")
            book = load_songbook(root)
        self.assertEqual(book.current, DEFAULT_SONG)
        self.assertEqual(settings_from_song(book).lowest_note, 33)
        json.dumps(book.songs)
