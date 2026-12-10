import csv
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import numpy as np

from midicontroller.gate import CONFIRM_HOPS, NoteGate
from midicontroller.settings import Settings

# Long enough for a verse and several passes of the chorus. One hop is about 5 ms.
DEBUG_SECONDS = 180


@dataclass(frozen=True)
class DebugHop:
    time_s: float
    rms_db: float
    peak: float
    midi: float
    confidence: float
    gate_open: bool
    edge: str
    clock_tick: int = 0
    clock_running: bool = False
    samples: np.ndarray | None = None


@dataclass(frozen=True)
class TakeMeta:
    sample_rate: int = 48000
    hop_size: int = 256
    silence_db: float = -50.0
    attack_db: float = 6.0
    release_hops: int = 8
    confidence: float = 0.75
    lowest_note: int = 40


def take_directory() -> Path:
    path = Path.home() / "Library" / "Application Support" / "MidiController" / "debug"
    path.mkdir(parents=True, exist_ok=True)
    return path


def new_take_path() -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return take_directory() / f"take-{stamp}.csv"


def meta_from_settings(settings: Settings) -> TakeMeta:
    return TakeMeta(
        sample_rate=settings.sample_rate,
        hop_size=settings.hop_size,
        silence_db=settings.silence_db,
        attack_db=settings.attack_db,
        release_hops=settings.release_hops,
        confidence=settings.confidence,
        lowest_note=settings.lowest_note,
    )


class TakeWriter:
    def __init__(self, path: Path, meta: TakeMeta) -> None:
        self.path = path
        self.meta = meta
        self.rows = 0
        self._file = path.open("w", encoding="utf-8", newline="")
        self._file.write(
            "# "
            f"sample_rate={meta.sample_rate} hop_size={meta.hop_size} "
            f"silence_db={meta.silence_db} attack_db={meta.attack_db} "
            f"release_hops={meta.release_hops} confidence={meta.confidence} "
            f"lowest_note={meta.lowest_note}\n"
        )
        self._file.write("time_s,rms_db,peak,midi,confidence,gate_open,edge,clock_tick,clock_running\n")

    def write(self, hops: list[DebugHop]) -> None:
        for hop in hops:
            open_bit = 1 if hop.gate_open else 0
            running_bit = 1 if hop.clock_running else 0
            self._file.write(
                f"{hop.time_s:.4f},{hop.rms_db:.2f},{hop.peak:.5f},"
                f"{hop.midi:.2f},{hop.confidence:.3f},{open_bit},{hop.edge},"
                f"{hop.clock_tick},{running_bit}\n"
            )
            self.rows += 1
        if hops:
            self._file.flush()

    def close(self) -> None:
        self._file.close()


def load_take(path: Path) -> tuple[TakeMeta, list[DebugHop]]:
    meta = TakeMeta()
    body: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            meta = _parse_meta(line)
        elif line.strip():
            body.append(line)
    hops: list[DebugHop] = []
    for row in csv.DictReader(body):
        hops.append(
            DebugHop(
                time_s=float(row["time_s"]),
                rms_db=float(row["rms_db"]),
                peak=float(row["peak"]),
                midi=float(row["midi"]),
                confidence=float(row["confidence"]),
                gate_open=row.get("gate_open", "0") == "1",
                edge=row.get("edge") or "",
                clock_tick=_clock_tick(row.get("clock_tick")),
                clock_running=row.get("clock_running", "0") == "1",
            )
        )
    return meta, hops


def recount_gate(
    hops: list[DebugHop],
    silence_db: float,
    attack_db: float,
    release_hops: int,
    confirm_hops: int = CONFIRM_HOPS,
) -> list[DebugHop]:
    """Same recording, with the gate run again at these thresholds."""
    gate = NoteGate(confirm_hops=confirm_hops)
    updated: list[DebugHop] = []
    for hop in hops:
        edges = gate.feed(hop.rms_db, silence_db, release_hops, attack_db)
        updated.append(replace(hop, gate_open=gate.open, edge="+".join(edges), samples=None))
    return updated


def replay_events(
    hops: list[DebugHop],
    silence_db: float,
    attack_db: float,
    release_hops: int,
    confirm_hops: int = CONFIRM_HOPS,
) -> list[tuple[float, str]]:
    gate = NoteGate(confirm_hops=confirm_hops)
    events: list[tuple[float, str]] = []
    for hop in hops:
        for edge in gate.feed(hop.rms_db, silence_db, release_hops, attack_db):
            events.append((hop.time_s, edge))
    return events


def format_report(
    hops: list[DebugHop],
    silence_db: float,
    attack_db: float,
    release_hops: int,
    confirm_hops: int = CONFIRM_HOPS,
) -> str:
    events = replay_events(hops, silence_db, attack_db, release_hops, confirm_hops)
    lines = [
        f"silence {silence_db:.1f} dB · attack {attack_db:.1f} dB · release {release_hops} hops",
        "",
    ]
    open_at: float | None = None
    for time_s, edge in events:
        if edge == "onset":
            if open_at is None:
                lines.append(f"{time_s:7.3f}  onset")
            else:
                lines.append(f"{time_s:7.3f}  onset     previous {(time_s - open_at) * 1000:.0f} ms")
            open_at = time_s
        else:
            if open_at is None:
                lines.append(f"{time_s:7.3f}  offset")
            else:
                lines.append(f"{time_s:7.3f}  offset    {(time_s - open_at) * 1000:.0f} ms")
            open_at = None
    lines.append("")
    lines.append("replay  " + summary_line(events))
    heard = [(hop.time_s, hop.edge) for hop in hops if hop.edge]
    lines.append("heard   " + summary_line(heard))
    if hops:
        lines.append(f"recorded {hops[-1].time_s:.1f} s, {len(hops)} hops")
    return "\n".join(lines)


def summary_line(events: list[tuple[float, str]]) -> str:
    onsets = [time_s for time_s, edge in events if "onset" in edge]
    ends = sum(1 for _time, edge in events if "offset" in edge)
    close = sum(1 for earlier, later in zip(onsets, onsets[1:]) if later - earlier < 0.07)
    onset_word = "onset" if len(onsets) == 1 else "onsets"
    end_word = "end" if ends == 1 else "ends"
    parts = [f"{len(onsets)} {onset_word}", f"{ends} {end_word}"]
    if close:
        parts.append(f"{close} onsets closer than 70 ms")
    return " · ".join(parts)


def _clock_tick(value: str | None) -> int:
    if not value:
        return 0
    try:
        return int(value)
    except ValueError:
        return 0


def _parse_meta(line: str) -> TakeMeta:
    values: dict[str, str] = {}
    for token in line[1:].split():
        if "=" not in token:
            continue
        key, value = token.split("=", 1)
        values[key] = value
    base = TakeMeta()
    return TakeMeta(
        sample_rate=int(values.get("sample_rate", base.sample_rate)),
        hop_size=int(values.get("hop_size", base.hop_size)),
        silence_db=float(values.get("silence_db", base.silence_db)),
        attack_db=float(values.get("attack_db", base.attack_db)),
        release_hops=int(values.get("release_hops", base.release_hops)),
        confidence=float(values.get("confidence", base.confidence)),
        lowest_note=int(values.get("lowest_note", base.lowest_note)),
    )
