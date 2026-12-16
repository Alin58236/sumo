from enum import Enum, auto
from pathlib import Path

import numpy as np
import soundfile as sf

BLOCK_FRAMES = 262144

LOSSY_FORMATS = {"MP3", "OGG"}
LOSSY_SUBTYPES = {
    "IMA_ADPCM",
    "MS_ADPCM",
    "GSM610",
    "G721_32",
    "G723_24",
    "G723_40",
    "VOX_ADPCM",
    "VORBIS",
    "OPUS",
}
LOSSY_SUBTYPE_PREFIXES = ("NMS_ADPCM_", "MPEG_")


class Kind(Enum):
    MISSING = auto()
    MONO = auto()
    MULTICHANNEL = auto()
    IDENTICAL = auto()
    LEFT_ONLY = auto()
    RIGHT_ONLY = auto()
    STEREO = auto()


WRITABLE_KINDS = {Kind.IDENTICAL, Kind.LEFT_ONLY, Kind.RIGHT_ONLY, Kind.STEREO}


def _read_blocks(path: Path):
    return sf.blocks(path, blocksize=BLOCK_FRAMES, dtype="float64", always_2d=True)


def classify(path: Path) -> Kind:
    if not path.is_file():
        return Kind.MISSING
    channels = sf.info(path).channels
    if channels == 1:
        return Kind.MONO
    if channels > 2:
        return Kind.MULTICHANNEL

    equal = left_zero = right_zero = True
    for block in _read_blocks(path):
        left, right = block[:, 0], block[:, 1]
        equal = equal and np.array_equal(left, right, equal_nan=True)
        left_zero = left_zero and not left.any()
        right_zero = right_zero and not right.any()
        if not (equal or left_zero or right_zero):
            return Kind.STEREO

    if equal:
        return Kind.IDENTICAL
    if right_zero:
        return Kind.LEFT_ONLY
    if left_zero:
        return Kind.RIGHT_ONLY
    return Kind.STEREO


def _is_lossy_info(info) -> bool:
    return (
        info.format in LOSSY_FORMATS
        or info.subtype in LOSSY_SUBTYPES
        or info.subtype.startswith(LOSSY_SUBTYPE_PREFIXES)
    )


def is_lossy(path: Path) -> bool:
    return _is_lossy_info(sf.info(path))


def _mono_block(block: np.ndarray, kind: Kind) -> np.ndarray:
    if kind is Kind.RIGHT_ONLY:
        return block[:, 1]
    if kind is Kind.STEREO:
        return (block[:, 0] + block[:, 1]) / 2
    return block[:, 0]


def write_mono(src: Path, dst: Path, kind: Kind) -> None:
    if kind not in WRITABLE_KINDS:
        raise ValueError(f"Cannot write mono for {kind.name}")

    info = sf.info(src)
    if _is_lossy_info(info):
        file_format, subtype = "WAV", "FLOAT"
    else:
        file_format, subtype = info.format, info.subtype

    raw = open(dst, "xb")
    try:
        with raw, sf.SoundFile(
            raw,
            "w",
            samplerate=info.samplerate,
            channels=1,
            format=file_format,
            subtype=subtype,
        ) as out:
            for block in _read_blocks(src):
                out.write(_mono_block(block, kind))
    except BaseException:
        dst.unlink(missing_ok=True)
        raise
