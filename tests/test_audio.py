import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

from sumo import audio
from sumo.audio import Kind, classify, is_lossy, write_mono
from tests.fixtures import make_wav

RATE = 48000


def noise(seed: int, frames: int = RATE) -> np.ndarray:
    return np.random.default_rng(seed).uniform(-0.5, 0.5, frames)


class TestAudio(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def wav(self, name: str, data: np.ndarray, **kwargs) -> Path:
        return make_wav(self.tmp / name, data, **kwargs)

    def test_not_a_file_is_missing(self):
        self.assertIs(classify(Path("")), Kind.MISSING)
        self.assertIs(classify(self.tmp), Kind.MISSING)
        self.assertIs(classify(self.tmp / "nope.wav"), Kind.MISSING)

    def test_classify_kinds(self):
        left = noise(1)
        zeros = np.zeros(RATE)
        cases = {
            Kind.MISSING: self.tmp / "gone.wav",
            Kind.MONO: self.wav("mono.wav", left[:, None]),
            Kind.MULTICHANNEL: self.wav("quad.wav", np.stack([left] * 4, axis=1)),
            Kind.IDENTICAL: self.wav("same.wav", np.stack([left, left], axis=1)),
            Kind.LEFT_ONLY: self.wav("left.wav", np.stack([left, zeros], axis=1)),
            Kind.RIGHT_ONLY: self.wav("right.wav", np.stack([zeros, left], axis=1)),
            Kind.STEREO: self.wav("stereo.wav", np.stack([left, noise(2)], axis=1)),
        }
        for expected, path in cases.items():
            with self.subTest(expected=expected):
                self.assertIs(classify(path), expected)

    def test_silent_stereo_is_identical(self):
        path = self.wav("silent.wav", np.zeros((RATE, 2)))
        self.assertIs(classify(path), Kind.IDENTICAL)

    def test_difference_after_first_block_is_stereo(self):
        self.addCleanup(setattr, audio, "BLOCK_FRAMES", audio.BLOCK_FRAMES)
        audio.BLOCK_FRAMES = 1024
        left = noise(1)
        right = left.copy()
        right[40000] += 0.25
        path = self.wav("late.wav", np.stack([left, right], axis=1))
        self.assertIs(classify(path), Kind.STEREO)

    def test_identical_24bit_is_bit_exact(self):
        self.addCleanup(setattr, audio, "BLOCK_FRAMES", audio.BLOCK_FRAMES)
        audio.BLOCK_FRAMES = 4096
        left = noise(1)
        src = self.wav("src.wav", np.stack([left, left], axis=1), subtype="PCM_24")
        dst = self.tmp / "out.wav"
        write_mono(src, dst, Kind.IDENTICAL)
        out, out_rate = sf.read(dst, dtype="int32", always_2d=True)
        source, _ = sf.read(src, dtype="int32", always_2d=True)
        info = sf.info(dst)
        self.assertEqual(out.shape[1], 1)
        self.assertEqual(out_rate, RATE)
        self.assertEqual(info.subtype, "PCM_24")
        np.testing.assert_array_equal(out[:, 0], source[:, 0])

    def test_right_only_keeps_right(self):
        right = noise(3)
        src = self.wav("src.wav", np.stack([np.zeros(RATE), right], axis=1))
        dst = self.tmp / "out.wav"
        write_mono(src, dst, Kind.RIGHT_ONLY)
        out, _ = sf.read(dst, dtype="int32", always_2d=True)
        source, _ = sf.read(src, dtype="int32", always_2d=True)
        self.assertEqual(out.shape[1], 1)
        np.testing.assert_array_equal(out[:, 0], source[:, 1])

    def test_left_only_keeps_left(self):
        left = noise(4)
        src = self.wav("src.wav", np.stack([left, np.zeros(RATE)], axis=1))
        dst = self.tmp / "out.wav"
        write_mono(src, dst, Kind.LEFT_ONLY)
        out, _ = sf.read(dst, dtype="int32", always_2d=True)
        source, _ = sf.read(src, dtype="int32", always_2d=True)
        np.testing.assert_array_equal(out[:, 0], source[:, 0])

    def test_stereo_is_average(self):
        data = np.stack([np.full(RATE, 0.5), np.full(RATE, 0.25)], axis=1)
        src = self.wav("src.wav", data, subtype="FLOAT")
        dst = self.tmp / "out.wav"
        write_mono(src, dst, Kind.STEREO)
        out, _ = sf.read(dst, dtype="float64", always_2d=True)
        self.assertEqual(out.shape, (RATE, 1))
        np.testing.assert_array_equal(out[:, 0], np.full(RATE, 0.375))

    def test_keeps_format_and_subtype(self):
        left = noise(1)
        src = self.wav(
            "src.aif",
            np.stack([left, left], axis=1),
            subtype="PCM_16",
            format="AIFF",
        )
        dst = self.tmp / "out.aif"
        write_mono(src, dst, Kind.IDENTICAL)
        info = sf.info(dst)
        self.assertEqual((info.format, info.subtype), ("AIFF", "PCM_16"))

    def test_lossy_source_becomes_float_wav(self):
        src = self.wav(
            "src.ogg",
            np.stack([noise(1), noise(2)], axis=1),
            subtype="VORBIS",
            format="OGG",
        )
        self.assertTrue(is_lossy(src))
        dst = self.tmp / "out.wav"
        write_mono(src, dst, Kind.STEREO)
        info = sf.info(dst)
        self.assertEqual((info.format, info.subtype, info.channels), ("WAV", "FLOAT", 1))

    def test_is_lossy_false_for_wav(self):
        src = self.wav("src.wav", noise(1)[:, None])
        self.assertFalse(is_lossy(src))

    def test_refuses_overwrite_and_bad_kind(self):
        left = noise(1)
        src = self.wav("src.wav", np.stack([left, left], axis=1))
        dst = self.tmp / "out.wav"
        dst.write_bytes(b"keep me")
        with self.assertRaises(FileExistsError):
            write_mono(src, dst, Kind.IDENTICAL)
        self.assertEqual(dst.read_bytes(), b"keep me")
        for kind in (Kind.MONO, Kind.MISSING, Kind.MULTICHANNEL):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                write_mono(src, self.tmp / "other.wav", kind)
        self.assertFalse((self.tmp / "other.wav").exists())

    def test_failed_write_removes_partial_output(self):
        self.addCleanup(setattr, audio, "BLOCK_FRAMES", audio.BLOCK_FRAMES)
        audio.BLOCK_FRAMES = 1024
        left = noise(1)
        src = self.wav("src.wav", np.stack([left, left], axis=1))
        dst = self.tmp / "out.wav"
        real_read_blocks = audio._read_blocks

        def failing_blocks(path):
            for index, block in enumerate(real_read_blocks(path)):
                if index == 3:
                    raise RuntimeError("disk gone")
                yield block

        with mock.patch.object(audio, "_read_blocks", failing_blocks):
            with self.assertRaises(RuntimeError):
                write_mono(src, dst, Kind.IDENTICAL)
        self.assertFalse(dst.exists())

    def test_constructor_failure_leaves_no_file(self):
        left = noise(1)
        src = self.wav("src.wav", np.stack([left, left], axis=1))
        dst = self.tmp / "out.wav"
        real_soundfile = sf.SoundFile

        def failing_constructor(file, mode="r", *args, **kwargs):
            if mode == "r":
                return real_soundfile(file, mode, *args, **kwargs)
            raise RuntimeError("boom")

        with mock.patch.object(audio.sf, "SoundFile", failing_constructor):
            with self.assertRaises(RuntimeError):
                write_mono(src, dst, Kind.IDENTICAL)
        self.assertFalse(dst.exists())

    def test_adpcm_source_is_lossy_and_keeps_frame_count(self):
        src = self.wav(
            "src.wav",
            np.stack([noise(1, 48984), noise(2, 48984)], axis=1),
            subtype="IMA_ADPCM",
        )
        self.assertTrue(is_lossy(src))
        dst = self.tmp / "out.wav"
        write_mono(src, dst, Kind.STEREO)
        info = sf.info(dst)
        self.assertEqual((info.format, info.subtype), ("WAV", "FLOAT"))
        self.assertEqual(info.frames, sf.info(src).frames)

    def test_identical_nan_float_is_identical(self):
        left = noise(1)
        left[100] = np.nan
        src = self.wav("nan.wav", np.stack([left, left], axis=1), subtype="FLOAT")
        self.assertIs(classify(src), Kind.IDENTICAL)


if __name__ == "__main__":
    unittest.main()
