import gzip
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import soundfile as sf

SAMPLE_REF = """<SampleRef>
	<FileRef>
		<RelativePathType Value="{rpt}" />
		<RelativePath Value="{rel}" />
		<Path Value="{path}" />
		<Type Value="1" />
		<LivePackName Value="" />
		<LivePackId Value="" />
		<OriginalFileSize Value="76104544" />
		<OriginalCrc Value="33254" />
		<SourceHint Value="" />
	</FileRef>
	<LastModDate Value="1790706747" />
	{source_context}
	<SampleUsageHint Value="0" />
	<DefaultDuration Value="18913754" />
	<DefaultSampleRate Value="48000" />
	<SamplesToAutoWarp Value="0" />
</SampleRef>"""

TRACK_TAGS = {
    "audio": "AudioTrack",
    "midi": "MidiTrack",
    "group": "GroupTrack",
    "return": "ReturnTrack",
}


def make_wav(
    path: Path,
    data: np.ndarray,
    samplerate: int = 48000,
    subtype: str = "PCM_24",
    format: str = "WAV",
) -> Path:
    sf.write(str(path), data, samplerate, subtype=subtype, format=format)
    return path


def _escape(value: str) -> str:
    return escape(value, {'"': "&quot;", "'": "&apos;"})


def _source_context(original_path: str | None) -> str:
    if original_path is None:
        return "<SourceContext />"
    return (
        '<SourceContext><Value><SourceContext Id="0"><OriginalFileRef>'
        '<FileRef Id="0">'
        '<RelativePathType Value="0" /><RelativePath Value="" />'
        f'<Path Value="{_escape(original_path)}" />'
        '<Type Value="1" /><LivePackName Value="" /><LivePackId Value="" />'
        '<OriginalFileSize Value="1" /><OriginalCrc Value="2" />'
        '<SourceHint Value="" /></FileRef></OriginalFileRef>'
        '<BrowserContentPath Value="" /></SourceContext></Value></SourceContext>'
    )


def _sample_ref(sample, source_context: str | None) -> str:
    if isinstance(sample, tuple):
        path, relative = sample
        rpt, rel = 3, relative
    else:
        path, rpt, rel = sample, 0, ""
    return SAMPLE_REF.format(
        rpt=rpt,
        rel=_escape(rel),
        path=_escape(path if isinstance(path, str) else Path(path).as_posix()),
        source_context=_source_context(source_context),
    )


def _clip(sample, clip_id: int, source_context: str | None) -> str:
    return (
        f'<AudioClip Id="{clip_id}" Time="0">\n'
        f"<Name Value=\"clip\" />\n{_sample_ref(sample, source_context)}\n</AudioClip>"
    )


def _clips(samples, first_id: int, source_context: str | None) -> str:
    return "\n".join(
        _clip(s, first_id + i, source_context) for i, s in enumerate(samples)
    )


def _track(spec: dict, track_id: int) -> str:
    tag = TRACK_TAGS[spec["kind"]]
    arrangement = spec.get("arrangement", [])
    session = spec.get("session", [])
    take_lanes = spec.get("take_lanes", [])
    freeze = spec.get("freeze", [])
    frozen = "true" if spec.get("frozen") else "false"
    ctx = spec.get("source_context")
    body = f"""<{tag} Id="{track_id}">
<Name>
	<EffectiveName Value="{_escape(spec["name"])}" />
	<UserName Value="" />
</Name>
<TakeLanes><TakeLanes><TakeLane Id="0"><ClipAutomation><Events>
{_clips(take_lanes, 300, ctx)}
</Events></ClipAutomation></TakeLane></TakeLanes></TakeLanes>
<Freeze Value="{frozen}" />
<DeviceChain>
	<MainSequencer>
		<ClipSlotList>
			<ClipSlot Id="0"><ClipSlot><Value>
{_clips(session, 100, ctx)}
			</Value></ClipSlot></ClipSlot>
		</ClipSlotList>
		<Sample><ArrangerAutomation><Events>
{_clips(arrangement, 200, ctx)}
		</Events></ArrangerAutomation></Sample>
	</MainSequencer>
	<FreezeSequencer>
		<ClipSlotList />
		<Sample><ArrangerAutomation><Events>
{_clips(freeze, 400, ctx)}
		</Events></ArrangerAutomation></Sample>
	</FreezeSequencer>
</DeviceChain>
</{tag}>"""
    return "\n".join("\t\t\t" + line for line in body.split("\n"))


def make_set(path: Path, tracks: list[dict]) -> Path:
    body = "\n".join(_track(spec, i + 1) for i, spec in enumerate(tracks))
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Ableton MajorVersion="5" MinorVersion="12.0_12300" Creator="Ableton Live 12.4.16">\n'
        "\t<LiveSet>\n\t\t<Tracks>\n"
        f"{body}\n"
        "\t\t</Tracks>\n\t</LiveSet>\n</Ableton>\n"
    ).replace("\n", "\r\n")
    path.write_bytes(gzip.compress(xml.encode("utf-8")))
    return path
