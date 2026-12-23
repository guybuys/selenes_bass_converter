import json
import tempfile
import unittest
from pathlib import Path

from midicontroller.settings import Settings, at_start_part, save_settings
from midicontroller.songs import (
    DEFAULT_SONG,
    EMPTY_SONG,
    Songbook,
    add_song,
    load_songbook,
    remember,
    save_songbook,
    settings_from_song,
    song_for_program,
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

    def test_the_retro_look_stays_with_the_machine(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            book = load_songbook(root)
            remember(book, Settings(retro_look=True, lowest_note=33))
            add_song(book, "Other", Settings(retro_look=True, lowest_note=40))
            save_songbook(book, root)
            loaded = load_songbook(root)
        self.assertTrue(loaded.retro_look)
        self.assertTrue(settings_from_song(loaded).retro_look)
        loaded.current = DEFAULT_SONG
        self.assertTrue(settings_from_song(loaded).retro_look)
        self.assertEqual(settings_from_song(loaded).lowest_note, 33)

    def test_the_idle_cue_stays_with_the_machine(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            book = load_songbook(root)
            remember(book, Settings(idle_cue=3, lowest_note=33))
            add_song(book, "Other", Settings(idle_cue=3, lowest_note=40))
            save_songbook(book, root)
            loaded = load_songbook(root)
        self.assertEqual(loaded.idle_cue, 3)
        self.assertEqual(settings_from_song(loaded).idle_cue, 3)
        self.assertNotIn("idle_cue", loaded.songs["Other"])
        loaded.current = DEFAULT_SONG
        self.assertEqual(settings_from_song(loaded).idle_cue, 3)
        self.assertEqual(settings_from_song(loaded).lowest_note, 33)

    def test_a_song_idle_cue_becomes_the_machine_cue(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            book = load_songbook(root)
            remember(book, Settings(lowest_note=33))
            add_song(book, "Englishman", Settings(lowest_note=40))
            save_songbook(book, root)
            path = root / "songs.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data.pop("idle_cue", None)
            data["songs"]["Let's dance it all away"]["idle_cue"] = 2
            data["songs"]["Englishman"]["idle_cue"] = 3
            path.write_text(json.dumps(data), encoding="utf-8")
            loaded = load_songbook(root)
        self.assertEqual(loaded.idle_cue, 3)
        self.assertEqual(settings_from_song(loaded).idle_cue, 3)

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
                    kick_channel=3,
                    snare_channel=5,
                ),
            )
            save_songbook(book, root)
            loaded = load_songbook(root)
        self.assertEqual(loaded.kick_channel, 3)
        self.assertEqual(loaded.snare_channel, 5)
        self.assertEqual(loaded.mode1_pc, 4)
        self.assertEqual(loaded.mode2_pc, 9)
        self.assertEqual(loaded.mode3_pc, 11)
        current = settings_from_song(loaded)
        self.assertEqual(current.kick_channel, 3)
        self.assertEqual(current.snare_channel, 5)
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

    def test_a_mainstage_program_selects_its_song_or_the_empty_patch(self) -> None:
        book = Songbook(
            songs={
                DEFAULT_SONG: {"song_pc": 4, "sends_midi": True},
                "Other": {"song_pc": 9, "sends_midi": True},
                EMPTY_SONG: {"song_pc": 0, "sends_midi": False},
            },
            idle_song=EMPTY_SONG,
        )
        self.assertEqual(song_for_program(book, 4), DEFAULT_SONG)
        self.assertEqual(song_for_program(book, 9), "Other")
        self.assertEqual(song_for_program(book, 2), EMPTY_SONG)
        book.songs["Also"] = {"song_pc": 4}
        self.assertIsNone(song_for_program(book, 4))
        self.assertIsNone(song_for_program(book, 0))

    def test_a_song_can_send_drums_without_bass(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            book = load_songbook(root)
            add_song(
                book,
                "Englishman",
                Settings(
                    sends_midi=False,
                    sends_drums=True,
                    active_mode=1,
                    show_test=True,
                    steampunk=True,
                    song_pc=8,
                    mode1_drums=True,
                    kick_db=-12.0,
                    snare_db=-24.0,
                    kick_note=36,
                    snare_note=37,
                ),
            )
            save_songbook(book, root)
            loaded = load_songbook(root)
        self.assertTrue(loaded.show_test)
        self.assertTrue(loaded.steampunk)
        settings = settings_from_song(loaded)
        self.assertFalse(settings.sends_midi)
        self.assertTrue(settings.sends_drums)
        self.assertTrue(settings.mode1_drums)
        self.assertTrue(settings.drums_forward)
        self.assertEqual(settings.kick_db, -12.0)
        self.assertEqual(settings.snare_db, -24.0)
        self.assertEqual(settings.kick_note, 36)
        self.assertEqual(settings.snare_note, 37)
        self.assertEqual(settings.song_pc, 8)
        self.assertTrue(settings.show_test)
        self.assertTrue(settings.steampunk)

    def test_a_song_opens_on_its_start_part(self) -> None:
        opened = at_start_part(
            Settings(active_mode=2, start_mode=1, mode1_sequence="D2", mode1_sequence_on=True)
        )
        self.assertEqual(opened.active_mode, 1)
        self.assertTrue(opened.sequence_on)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            book = load_songbook(root)
            remember(book, Settings(start_mode=3, active_mode=1))
            save_songbook(book, root)
            loaded = load_songbook(root)
        self.assertEqual(settings_from_song(loaded).start_mode, 3)
        self.assertEqual(at_start_part(settings_from_song(loaded)).active_mode, 3)

    def test_osmosis_part_one_gains_its_line_once(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "songs.json").write_text(
                json.dumps({"current": "Osmosis", "songs": {"Osmosis": {"octave": 0, "mode1_octave": "third"}}}),
                encoding="utf-8",
            )
            book = load_songbook(path)
            self.assertEqual(book.songs["Osmosis"]["mode1_sequence"], "D2 E2 A2 F2 D2 E2 A2 A2")
            self.assertEqual(book.songs["Osmosis"]["quantize"], "two")
            self.assertEqual(book.songs["Osmosis"]["active_mode"], 1)
            book.songs["Osmosis"]["mode1_sequence"] = ""
            save_songbook(book, path)
            again = load_songbook(path)
        self.assertEqual(again.songs["Osmosis"]["mode1_sequence"], "")

    def test_an_old_songbook_gains_an_empty_patch(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "songs.json").write_text(
                json.dumps(
                    {
                        "current": "Let's dance it all away",
                        "songs": {"Let's dance it all away": {"octave": 1}},
                    }
                ),
                encoding="utf-8",
            )
            book = load_songbook(path)
        self.assertIn(EMPTY_SONG, book.songs)
        self.assertFalse(book.songs[EMPTY_SONG]["sends_midi"])
        self.assertEqual(song_for_program(book, 12), EMPTY_SONG)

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
