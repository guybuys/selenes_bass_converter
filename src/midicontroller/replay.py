import argparse
from dataclasses import replace
from pathlib import Path

from midicontroller.analyze import analyze_samples
from midicontroller.debug_log import format_report, load_take
from midicontroller.settings import Settings
from midicontroller.wav_file import read_wav


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run a debug take through the note gate again, with other thresholds if you want."
    )
    parser.add_argument("path", type=Path)
    parser.add_argument("--silence", type=float, default=None, help="Silence threshold in dB")
    parser.add_argument("--attack", type=float, default=None, help="Attack rise in dB")
    parser.add_argument("--release", type=int, default=None, help="Quiet hops before a note ends")
    parser.add_argument("--lowest", type=int, default=None, help="Lowest MIDI note, used when the file is WAV")
    args = parser.parse_args(argv)

    if args.path.suffix.lower() == ".wav":
        samples, rate = read_wav(args.path)
        settings = Settings(sample_rate=rate)
        if args.silence is not None:
            settings = replace(settings, silence_db=args.silence)
        if args.attack is not None:
            settings = replace(settings, attack_db=args.attack)
        if args.release is not None:
            settings = replace(settings, release_hops=args.release)
        if args.lowest is not None:
            settings = replace(settings, lowest_note=args.lowest)
        hops = analyze_samples(samples, rate, settings)
        silence, attack, release = settings.silence_db, settings.attack_db, settings.release_hops
    else:
        meta, hops = load_take(args.path)
        silence = meta.silence_db if args.silence is None else args.silence
        attack = meta.attack_db if args.attack is None else args.attack
        release = meta.release_hops if args.release is None else args.release
    print(format_report(hops, silence, attack, release))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
