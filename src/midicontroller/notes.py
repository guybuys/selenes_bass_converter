import math

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")

# YIN needs two periods of the lowest note inside the analysis window.
PERIODS_IN_WINDOW = 2
# Tuning is not in a hurry, so it listens down to a low B regardless of the song.
TUNER_LOWEST_NOTE = 23


def note_name(midi_note: int) -> str:
    return f"{NOTE_NAMES[midi_note % 12]}{(midi_note // 12) - 1}"


def midi_to_hz(midi: float) -> float:
    return 440.0 * 2.0 ** ((midi - 69.0) / 12.0)


def quantize_midi(midi: float) -> int:
    return max(0, min(127, int(math.floor(midi + 0.5))))


def cents_off(midi: float) -> float:
    """How far the pitch sits from the nearest semitone. Sharp is positive."""
    return (midi - quantize_midi(midi)) * 100.0


def analysis_window(lowest_note: int, sample_rate: int, hop_size: int) -> int:
    frequency = midi_to_hz(lowest_note)
    needed = math.ceil((PERIODS_IN_WINDOW * sample_rate) / frequency)
    size = 1
    while size < max(needed, hop_size):
        size *= 2
    return min(size, 8192)


def level_window(lowest_note: int, sample_rate: int, hop_size: int) -> int:
    """One cycle of the lowest note, so a hop never falls in only the quiet half."""
    needed = math.ceil(sample_rate / midi_to_hz(lowest_note))
    size = 1
    while size < max(needed, hop_size):
        size *= 2
    return min(size, 8192)


def pitch_window(lowest_note: int, sample_rate: int, hop_size: int, tuner: bool = False) -> int:
    """The song's lowest note keeps MIDI quick. The tuner uses a low B instead."""
    floor = TUNER_LOWEST_NOTE if tuner else lowest_note
    return analysis_window(floor, sample_rate, hop_size)


def latency_ms(window: int, sample_rate: int) -> float:
    return window / sample_rate * 1000.0
