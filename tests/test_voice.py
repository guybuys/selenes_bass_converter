import unittest

from midicontroller.settings import Settings
from midicontroller.voice import PitchVoice, RepeatOctave


class PitchVoiceTests(unittest.TestCase):
    def test_a_pitch_jump_does_not_start_another_note(self) -> None:
        voice = PitchVoice()
        settings = Settings(pitch_bend=False)
        first = voice.update(True, 40.0, 0.9, settings)
        self.assertEqual([event.kind for event in first], ["note_on"])
        self.assertEqual(first[0].note, 40)
        self.assertEqual(voice.update(True, 52.0, 0.95, settings), [])
        self.assertEqual(voice.note, 40)
        ended = voice.update(False, 52.0, 0.95, settings)
        self.assertEqual([event.kind for event in ended], ["note_off"])
        self.assertIsNone(voice.note)
        self.assertEqual(voice.update(False, 0.0, 0.0, settings), [])

    def test_a_new_onset_plays_the_next_note_after_the_window_settles(self) -> None:
        voice = PitchVoice()
        settings = Settings(pitch_bend=False)
        voice.update(True, 40.0, 0.9, settings)
        ended = voice.update(True, 40.0, 0.9, settings, new_onset=True, settle_hops=2)
        self.assertEqual([event.kind for event in ended], ["note_off"])
        self.assertIsNone(voice.note)
        self.assertEqual(voice.update(True, 52.0, 0.95, settings), [])
        started = voice.update(True, 52.0, 0.95, settings)
        self.assertEqual([event.kind for event in started], ["note_on"])
        self.assertEqual(started[0].note, 52)
        self.assertEqual(voice.update(True, 47.0, 0.95, settings), [])


class RepeatOctaveTests(unittest.TestCase):
    def shifts(self, gaps_ms: list[float], note: int = 41) -> list[int]:
        run = RepeatOctave()
        hop = 0
        out = []
        for gap in gaps_ms:
            hop += int(round(gap / 5.0))
            out.append(note + run.shift(note, hop, 5.0))
        return out

    def test_the_second_repeat_already_goes_up(self) -> None:
        self.assertEqual(self.shifts([0, 200, 200, 200, 200]), [41, 53, 41, 53, 41])

    def test_the_prechorus_waits_until_the_third_note(self) -> None:
        run = RepeatOctave()
        hop = 0
        notes = []
        for gap in (0, 200, 200, 200, 200):
            hop += int(round(gap / 5.0))
            notes.append(41 + run.shift(41, hop, 5.0, first_up=3))
        self.assertEqual(notes, [41, 41, 53, 41, 53])

    def test_a_slower_gap_or_a_new_pitch_starts_over(self) -> None:
        run = RepeatOctave()
        self.assertEqual(run.shift(41, 0, 5.0), 0)
        self.assertEqual(run.shift(41, 40, 5.0), 12)
        self.assertEqual(run.shift(41, 100, 5.0), 0)
        self.assertEqual(run.shift(43, 140, 5.0), 0)
        self.assertEqual(run.shift(43, 180, 5.0), 12)
        self.assertEqual(run.shift(43, 220, 5.0), 0)

    def test_the_voice_plays_the_second_fast_repeat_an_octave_up(self) -> None:
        voice = PitchVoice()
        settings = Settings(pitch_bend=False, confidence=0.8, lowest_note=33)
        notes = []
        for _ in range(5):
            if voice.note is None:
                events = voice.update(True, 41.2, 0.95, settings)
            else:
                voice.update(True, 41.2, 0.95, settings, new_onset=True, settle_hops=0)
                events = voice.update(True, 41.2, 0.95, settings)
            notes.append(events[-1].note)
            for _hop in range(40):
                voice.update(True, 41.2, 0.95, settings)
        self.assertEqual(notes, [41, 53, 41, 53, 41])

    def test_a_short_rest_between_eighths_keeps_the_run(self) -> None:
        voice = PitchVoice()
        settings = Settings(pitch_bend=False, confidence=0.8, lowest_note=33)
        notes = []
        for _ in range(5):
            if voice.note is None:
                events = voice.update(True, 41.2, 0.95, settings)
            else:
                voice.update(True, 41.2, 0.95, settings, new_onset=True, settle_hops=0)
                events = voice.update(True, 41.2, 0.95, settings)
            notes.append(events[-1].note)
            for _hop in range(20):
                voice.update(True, 41.2, 0.95, settings)
            for _hop in range(15):
                voice.update(False, 0.0, 0.0, settings)
        self.assertEqual(notes, [41, 53, 41, 53, 41])

    def test_a_real_rest_starts_the_octave_run_over(self) -> None:
        voice = PitchVoice()
        settings = Settings(pitch_bend=False, confidence=0.8, lowest_note=33)
        notes = []
        for index in range(4):
            if voice.note is None:
                events = voice.update(True, 41.2, 0.95, settings)
            else:
                voice.update(True, 41.2, 0.95, settings, new_onset=True, settle_hops=0)
                events = voice.update(True, 41.2, 0.95, settings)
            notes.append(events[-1].note)
            closed = 80 if index == 1 else 10
            for _hop in range(closed):
                voice.update(False, 0.0, 0.0, settings)
        self.assertEqual(notes, [41, 53, 41, 53])
