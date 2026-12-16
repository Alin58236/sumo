import argparse
from pathlib import Path

from sumo.convert import (
    FAILURES,
    Event,
    LiveRunningError,
    convert,
    default_output_dir,
    describe_failure,
)
from sumo.live import is_live_running

_PREFIXES = {"ok": "OK   ", "warn": "WARN ", "info": "     "}


def _track_list(text: str) -> list[int]:
    try:
        return [int(part) for part in text.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid track list: {text!r}") from None


def _print_event(event: Event) -> None:
    print(f"{_PREFIXES[event.level]}{event.message}")


def main(argv: list[str] | None = None, live_running=is_live_running) -> int:
    parser = argparse.ArgumentParser(
        prog="sumo", description="Convert stereo clips in an Ableton Live set to mono."
    )
    parser.add_argument("set", type=Path, help="path to the .als set")
    parser.add_argument(
        "--tracks",
        type=_track_list,
        required=True,
        help="comma-separated track numbers, e.g. 1,3",
    )
    parser.add_argument(
        "--out", type=Path, help="output folder (default: <project>/Samples/Mono)"
    )
    args = parser.parse_args(argv)

    if not args.set.is_file():
        print(f"Set not found: {args.set}")
        return 1

    out_dir = args.out or default_output_dir(args.set)
    try:
        result = convert(
            args.set, args.tracks, out_dir, on_event=_print_event, live_running=live_running
        )
    except FAILURES as error:
        print(describe_failure(error))
        return 2 if isinstance(error, LiveRunningError) else 1

    print(f"{result.converted} clip(s) converted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
