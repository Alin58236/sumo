import gzip
import os
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import soundfile as sf

from sumo import als, audio
from sumo.live import is_live_running


@dataclass(frozen=True)
class Event:
    level: Literal["ok", "warn", "info"]
    message: str


@dataclass
class Result:
    new_set: Path | None
    converted: int
    events: list[Event] = field(default_factory=list)


class LiveRunningError(RuntimeError):
    pass


UNREADABLE_SET_ERRORS = (gzip.BadGzipFile, EOFError, zlib.error, UnicodeDecodeError)
FAILURES = (LiveRunningError, ValueError, OSError, EOFError, zlib.error)


def describe_failure(error: BaseException) -> str:
    if isinstance(error, LiveRunningError):
        return "Close Ableton Live first."
    if isinstance(error, UNREADABLE_SET_ERRORS):
        return "Not a valid Ableton Live set (.als)."
    if isinstance(error, OSError):
        reason = error.strerror or error.__class__.__name__
        target = error.filename or "files"
        return f"Cannot write {target}: {reason}"
    return str(error)


_KEPT_MESSAGES = {
    audio.Kind.IDENTICAL: ("ok", "identical L/R, kept L"),
    audio.Kind.LEFT_ONLY: ("ok", "right channel silent, kept L"),
    audio.Kind.RIGHT_ONLY: ("ok", "left channel silent, kept R"),
    audio.Kind.STEREO: ("warn", "real stereo, summed (L+R)/2: check phase"),
}


def default_output_dir(set_path: Path) -> Path:
    return set_path.parent / "Samples" / "Mono"


def is_inside(folder: Path, project_dir: Path) -> bool:
    return Path(folder).resolve().is_relative_to(Path(project_dir).resolve())


def stereo_count(track: als.Track) -> int:
    count = 0
    for use in track.uses:
        try:
            if use.path.is_file() and sf.info(use.path).channels == 2:
                count += 1
        except (RuntimeError, OSError):
            continue
    return count


def free_path(path: Path) -> Path:
    candidate, number = path, 1
    while candidate.exists():
        number += 1
        candidate = path.with_name(f"{path.stem} {number}{path.suffix}")
    return candidate


def _select_tracks(tracks: list[als.Track], indices: list[int]) -> list[als.Track]:
    by_index = {track.index: track for track in tracks}
    selected = []
    for index in indices:
        track = by_index.get(index)
        if track is None:
            raise ValueError(f"Track {index} is not an audio track")
        if track.frozen:
            raise ValueError(f"Track {index} ({track.name}) is frozen: unfreeze it first")
        selected.append(track)
    return selected


def _write_unique(src: Path, wanted: Path, kind: audio.Kind) -> Path:
    dst = free_path(wanted)
    try:
        audio.write_mono(src, dst, kind)
    except FileExistsError:
        dst = free_path(wanted)
        audio.write_mono(src, dst, kind)
    return dst


def _new_ref(dst: Path, project_dir: Path) -> als.NewRef:
    relative = (
        dst.resolve().relative_to(project_dir.resolve()).as_posix()
        if is_inside(dst, project_dir)
        else None
    )
    stat = dst.stat()
    return als.NewRef(
        path=dst, relative=relative, size=stat.st_size, mod_date=int(stat.st_mtime)
    )


def _convert_source(
    src: Path,
    name: str,
    out_dir: Path,
    project_dir: Path,
    emit: Callable[[Literal["ok", "warn", "info"], str], None],
    prepare_out_dir: Callable[[], None],
) -> als.NewRef | None:
    try:
        kind = audio.classify(src)
        if kind is audio.Kind.MISSING:
            emit("warn", f"{name}: file missing, skipped")
            return None
        if kind is audio.Kind.MONO:
            emit("warn", f"{name}: already mono, skipped")
            return None
        if kind is audio.Kind.MULTICHANNEL:
            emit("warn", f"{name}: {sf.info(src).channels} channels, skipped")
            return None
        extension = ".wav" if audio.is_lossy(src) else src.suffix
    except (RuntimeError, OSError):
        emit("warn", f"{name}: can't read (unsupported or damaged), skipped")
        return None

    prepare_out_dir()
    try:
        dst = _write_unique(src, out_dir / f"{src.stem} (mono){extension}", kind)
    except (RuntimeError, OSError) as error:
        reason = getattr(error, "strerror", None) or error.__class__.__name__
        emit("warn", f"{name}: couldn't write the mono file ({reason}), skipped")
        return None

    level, message = _KEPT_MESSAGES[kind]
    emit(level, f"{name}: {message}")
    return _new_ref(dst, project_dir)


def convert(
    set_path: Path,
    track_indices: list[int],
    out_dir: Path,
    on_event: Callable[[Event], None] = lambda e: None,
    live_running: Callable[[], bool] = is_live_running,
) -> Result:
    if live_running():
        raise LiveRunningError("Close Ableton Live first.")

    set_path = Path(os.path.abspath(set_path))
    out_dir = Path(os.path.abspath(out_dir))
    project_dir = set_path.parent
    xml = als.load_set(set_path)
    tracks = _select_tracks(
        als.parse_tracks(xml, project_dir), list(dict.fromkeys(track_indices))
    )

    events: list[Event] = []

    def emit(level: Literal["ok", "warn", "info"], message: str) -> None:
        event = Event(level, message)
        events.append(event)
        on_event(event)

    out_dir_ready = False

    def prepare_out_dir() -> None:
        nonlocal out_dir_ready
        if not out_dir_ready:
            out_dir.mkdir(parents=True, exist_ok=True)
            out_dir_ready = True

    uses_by_source: dict[Path, list[als.SampleUse]] = {}
    for track in tracks:
        for use in track.uses:
            uses_by_source.setdefault(use.path.resolve(), []).append(use)

    edits: list[tuple[als.SampleUse, als.NewRef]] = []
    for src, uses in uses_by_source.items():
        new_ref = _convert_source(
            src, uses[0].path.name, out_dir, project_dir, emit, prepare_out_dir
        )
        if new_ref is not None:
            edits.extend((use, new_ref) for use in uses)

    if not edits:
        emit("info", "Nothing to convert")
        return Result(new_set=None, converted=0, events=events)

    new_set = free_path(set_path.with_name(f"{set_path.stem} (mono).als"))
    als.save_set(new_set, als.repoint(xml, edits))
    emit("info", f"New set: {new_set}")
    return Result(new_set=new_set, converted=len(edits), events=events)
