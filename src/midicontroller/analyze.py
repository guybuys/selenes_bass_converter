import math

import numpy as np

from midicontroller.debug_log import DebugHop
from midicontroller.gate import LevelMeasure, NoteGate
from midicontroller.notes import analysis_window, level_window
from midicontroller.pitch_watch import PitchWatch
from midicontroller.settings import Settings
from midicontroller.yin import PitchEstimator


def hop_brightness_db(block: np.ndarray, sample_rate: int) -> float:
    """Level above 1 kHz in one hop. A pluck shows up here before the pitch name does."""
    frame = np.asarray(block, dtype=np.float32).reshape(-1)
    if frame.size == 0:
        return -120.0
    window = np.hanning(frame.size).astype(np.float32)
    spec = np.abs(np.fft.rfft(frame * window))
    keep = np.fft.rfftfreq(frame.size, 1.0 / sample_rate) >= 1000.0
    return 10.0 * math.log10(float(np.sum(spec[keep] ** 2)) + 1e-12)


def high_band_db(samples: np.ndarray, sample_rate: int, hop_size: int) -> np.ndarray:
    """Level above 1 kHz for each hop. A pluck shows up here before the pitch name does."""
    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    count = audio.size // hop_size
    out = np.empty(count, dtype=np.float64)
    for index in range(count):
        out[index] = hop_brightness_db(audio[index * hop_size : (index + 1) * hop_size], sample_rate)
    return out


def analyze_samples(samples: np.ndarray, sample_rate: int, settings: Settings) -> list[DebugHop]:
    """Run the live measurement over a whole recording. Nothing is sent to MIDI."""
    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    hop_size = settings.hop_size
    window = analysis_window(settings.lowest_note, sample_rate, hop_size)
    pitch = PitchEstimator(window, sample_rate)
    level = LevelMeasure(level_window(settings.lowest_note, sample_rate, hop_size))
    gate = NoteGate()
    watch = PitchWatch()
    hops: list[DebugHop] = []
    count = audio.size // hop_size
    for index in range(count):
        block = audio[index * hop_size : (index + 1) * hop_size]
        peak = float(np.max(np.abs(block))) if block.size else 0.0
        rms_db = level.push(block)
        detected, confidence = pitch.push(block)
        edges = gate.feed(rms_db, settings.silence_db, settings.release_hops, settings.attack_db)
        extra = watch.feed(
            gate.open,
            detected,
            confidence,
            rms_db,
            level_onset="onset" in edges,
            settings=settings,
            bright_db=hop_brightness_db(block, sample_rate),
        )
        if extra and "onset" not in edges:
            gate.acknowledge(rms_db)
        edges = edges + extra
        hops.append(
            DebugHop(
                time_s=index * hop_size / sample_rate,
                rms_db=rms_db,
                peak=peak,
                midi=detected if detected > 0 else 0.0,
                confidence=confidence,
                gate_open=gate.open,
                edge="+".join(edges),
            )
        )
    return hops
