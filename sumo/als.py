import gzip
import re
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from xml.sax.saxutils import escape, unescape

_UNESCAPE_ENTITIES = {"&quot;": '"', "&apos;": "'"}
_TRACK_START = re.compile(r"<(AudioTrack|MidiTrack|GroupTrack|ReturnTrack) Id=")
_AUDIO_CLIP = re.compile(r"<AudioClip\b[^>]*>.*?</AudioClip>", re.DOTALL)
_FREEZE_SEQUENCER = re.compile(r"<FreezeSequencer\b.*?</FreezeSequencer>", re.DOTALL)
_SAMPLE_REF = re.compile(r"<SampleRef>.*?</SampleRef>", re.DOTALL)
_FILE_REF = re.compile(r"<FileRef>.*?</FileRef>", re.DOTALL)
_PROJECT_RELATIVE = "3"
_OUTSIDE_PROJECT = "0"
_ESCAPE_ENTITIES = {'"': "&quot;"}


@dataclass(frozen=True)
class SampleUse:
    track_index: int
    path: Path
    start: int
    end: int


@dataclass(frozen=True)
class NewRef:
    path: Path
    relative: str | None
    size: int
    mod_date: int


@dataclass(frozen=True)
class Track:
    index: int
    name: str
    frozen: bool
    uses: tuple[SampleUse, ...]


def load_set(path: Path) -> str:
    return gzip.decompress(Path(path).read_bytes()).decode("utf-8")


def _value(tag: str, text: str) -> str | None:
    match = re.search(rf'<{tag} Value="([^"]*)"', text)
    return unescape(match.group(1), _UNESCAPE_ENTITIES) if match else None


def _resolve_path(sample_ref: str, project_dir: Path) -> Path:
    file_ref = _FILE_REF.search(sample_ref).group(0)
    stored = _value("Path", file_ref) or ""
    relative = _value("RelativePath", file_ref) or ""
    in_project = None
    if _value("RelativePathType", file_ref) == _PROJECT_RELATIVE and relative:
        in_project = project_dir / relative
        if in_project.is_file():
            return in_project
    if stored and Path(stored).is_file():
        return Path(stored)
    if not stored and in_project is not None:
        return in_project
    return Path(stored)


def _track_uses(
    track_xml: str, offset: int, index: int, project_dir: Path
) -> tuple[SampleUse, ...]:
    frozen_ranges = [m.span() for m in _FREEZE_SEQUENCER.finditer(track_xml)]
    uses = []
    for clip in _AUDIO_CLIP.finditer(track_xml):
        if any(lo <= clip.start() < hi for lo, hi in frozen_ranges):
            continue
        sample_ref = _SAMPLE_REF.search(clip.group(0))
        if sample_ref is None:
            continue
        start = offset + clip.start() + sample_ref.start()
        uses.append(
            SampleUse(
                track_index=index,
                path=_resolve_path(sample_ref.group(0), project_dir),
                start=start,
                end=start + len(sample_ref.group(0)),
            )
        )
    return tuple(uses)


def _tracks_section(xml: str) -> tuple[int, int]:
    start = xml.find("<Tracks>")
    if start == -1:
        return 0, len(xml)
    end = xml.find("</Tracks>", start)
    return start, len(xml) if end == -1 else end


def parse_tracks(xml: str, project_dir: Path) -> list[Track]:
    tracks = []
    live_index = 0
    section_start, section_end = _tracks_section(xml)
    for start_tag in _TRACK_START.finditer(xml, section_start, section_end):
        tag = start_tag.group(1)
        end = xml.index(f"</{tag}>", start_tag.end()) + len(f"</{tag}>")
        if tag == "ReturnTrack":
            continue
        live_index += 1
        if tag != "AudioTrack":
            continue
        track_xml = xml[start_tag.start() : end]
        tracks.append(
            Track(
                index=live_index,
                name=_value("EffectiveName", track_xml) or "",
                frozen=_value("Freeze", track_xml) == "true",
                uses=_track_uses(track_xml, start_tag.start(), live_index, project_dir),
            )
        )
    return tracks


def _set_value(tag: str, value: str, text: str) -> str:
    edited, count = re.subn(
        rf'(<{tag} Value=")[^"]*(")',
        lambda m: m.group(1) + escape(value, _ESCAPE_ENTITIES) + m.group(2),
        text,
    )
    if count != 1:
        raise ValueError(f"Expected one <{tag}> to repoint, found {count}")
    return edited


def _repoint_sample_ref(sample_ref: str, new: NewRef) -> str:
    file_ref = _FILE_REF.search(sample_ref)
    if new.relative is None:
        relative_type, relative = _OUTSIDE_PROJECT, ""
    else:
        relative_type = _PROJECT_RELATIVE
        relative = PureWindowsPath(new.relative).as_posix()
    edited_ref = file_ref.group(0)
    for tag, value in (
        ("RelativePathType", relative_type),
        ("RelativePath", relative),
        ("Path", new.path.as_posix()),
        ("OriginalFileSize", str(new.size)),
        ("OriginalCrc", "0"),
    ):
        edited_ref = _set_value(tag, value, edited_ref)
    after_ref = sample_ref[file_ref.end() :]
    context = after_ref.find("<SourceContext")
    split = len(after_ref) if context == -1 else context
    after_ref = _set_value("LastModDate", str(new.mod_date), after_ref[:split]) + after_ref[split:]
    return sample_ref[: file_ref.start()] + edited_ref + after_ref


def repoint(xml: str, edits: list[tuple[SampleUse, NewRef]]) -> str:
    for use, new in sorted(edits, key=lambda edit: edit[0].start, reverse=True):
        xml = xml[: use.start] + _repoint_sample_ref(xml[use.start : use.end], new) + xml[use.end :]
    return xml


def save_set(path: Path, xml: str) -> None:
    data = gzip.compress(xml.encode("utf-8"), mtime=0)
    with open(path, "xb") as file:
        try:
            file.write(data)
        except BaseException:
            file.close()
            Path(path).unlink()
            raise
