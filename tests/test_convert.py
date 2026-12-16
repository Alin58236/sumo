import gzip
import hashlib
import os
import re
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

from sumo import als
from sumo.convert import (
    LiveRunningError,
    convert,
    default_output_dir,
    free_path,
    is_inside,
    stereo_count,
)
from tests.fixtures import make_set, make_wav

RNG = np.random.default_rng(7)


def noise(frames: int = 48000) -> np.ndarray:
    return RNG.uniform(-0.5, 0.5, size=(frames, 1))


def identical(frames: int = 48000) -> np.ndarray:
    return np.repeat(noise(frames), 2, axis=1)


def duration_of(sample_ref: str) -> str:
    return re.search(r'<DefaultDuration Value="(\d+)"', sample_ref).group(1)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestConvert(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name) / "proj"
        self.dir.mkdir()
        self.set_path = self.dir / "song.als"
        self.out_dir = default_output_dir(self.set_path)

    def convert(self, indices, **kwargs):
        kwargs.setdefault("live_running", lambda: False)
        return convert(self.set_path, indices, self.out_dir, **kwargs)

    def tracks_of(self, path: Path):
        return als.parse_tracks(als.load_set(path), path.parent)

    def test_converts_and_writes_new_set(self):
        src = make_wav(self.dir / "a.wav", identical())
        make_set(self.set_path, [{"kind": "audio", "name": "Gtr", "arrangement": [src]}])
        set_hash, src_hash = digest(self.set_path), digest(src)

        result = self.convert([1])

        self.assertEqual(result.new_set, self.dir / "song (mono).als")
        self.assertEqual(result.converted, 1)
        mono = self.out_dir / "a (mono).wav"
        self.assertEqual(sf.info(mono).channels, 1)
        xml = als.load_set(result.new_set)
        use = als.parse_tracks(xml, self.dir)[0].uses[0]
        self.assertEqual(use.path, mono)
        self.assertIn(
            '<RelativePath Value="Samples/Mono/a (mono).wav" />', xml[use.start : use.end]
        )
        sample_ref = xml[use.start : use.end]
        self.assertIn('<RelativePathType Value="3" />', sample_ref)
        original_use = self.tracks_of(self.set_path)[0].uses[0]
        original_ref = als.load_set(self.set_path)[original_use.start : original_use.end]
        self.assertEqual(duration_of(sample_ref), duration_of(original_ref))
        self.assertEqual(sf.info(mono).frames, sf.info(src).frames)
        self.assertEqual(digest(self.set_path), set_hash)
        self.assertEqual(digest(src), src_hash)
        self.assertEqual(result.events[-1].level, "info")
        self.assertEqual(result.events[-1].message, f"New set: {result.new_set}")

    def test_event_messages_and_callback(self):
        src = make_wav(self.dir / "a.wav", identical())
        make_set(self.set_path, [{"kind": "audio", "name": "Gtr", "arrangement": [src]}])
        seen = []

        result = self.convert([1], on_event=seen.append)

        self.assertEqual(seen, result.events)
        self.assertEqual(
            [(e.level, e.message) for e in result.events[:1]],
            [("ok", "a.wav: identical L/R, kept L")],
        )

    def test_one_sided_and_stereo_messages(self):
        zeros = np.zeros((48000, 1))
        left = make_wav(self.dir / "l.wav", np.hstack([noise(), zeros]))
        right = make_wav(self.dir / "r.wav", np.hstack([zeros, noise()]))
        both = make_wav(self.dir / "s.wav", np.hstack([noise(), noise()]))
        make_set(
            self.set_path,
            [{"kind": "audio", "name": "T", "arrangement": [left, right, both]}],
        )

        result = self.convert([1])

        messages = {(e.level, e.message) for e in result.events}
        self.assertIn(("ok", "l.wav: right channel silent, kept L"), messages)
        self.assertIn(("ok", "r.wav: left channel silent, kept R"), messages)
        self.assertIn(
            ("warn", "s.wav: real stereo, summed (L+R)/2: check phase"), messages
        )
        self.assertEqual(result.converted, 3)

    def test_multichannel_message(self):
        src = make_wav(self.dir / "q.wav", np.hstack([noise()] * 4))
        make_set(self.set_path, [{"kind": "audio", "name": "T", "arrangement": [src]}])

        result = self.convert([1])

        self.assertIn(("warn", "q.wav: 4 channels, skipped"), [(e.level, e.message) for e in result.events])

    def test_shared_file_converted_once(self):
        src = make_wav(self.dir / "a.wav", identical())
        make_set(
            self.set_path,
            [
                {"kind": "audio", "name": "One", "arrangement": [src], "session": [src]},
                {"kind": "audio", "name": "Two", "arrangement": [src]},
            ],
        )

        result = self.convert([1])

        self.assertEqual(result.converted, 2)
        self.assertEqual(len(list(self.out_dir.iterdir())), 1)
        one, two = self.tracks_of(result.new_set)
        mono = self.out_dir / "a (mono).wav"
        self.assertEqual({u.path for u in one.uses}, {mono})
        self.assertEqual([u.path for u in two.uses], [src])

    def test_skips_emit_warnings_and_no_set_when_nothing_converted(self):
        mono = make_wav(self.dir / "m.wav", noise())
        make_set(
            self.set_path,
            [{"kind": "audio", "name": "T", "arrangement": [mono, self.dir / "gone.wav"]}],
        )

        result = self.convert([1])

        self.assertIsNone(result.new_set)
        self.assertEqual(result.converted, 0)
        self.assertEqual(
            [(e.level, e.message) for e in result.events],
            [
                ("warn", "m.wav: already mono, skipped"),
                ("warn", "gone.wav: file missing, skipped"),
                ("info", "Nothing to convert"),
            ],
        )
        self.assertFalse(self.out_dir.exists())
        self.assertEqual(list(self.dir.glob("*.als")), [self.set_path])

    def test_never_overwrites_on_second_run(self):
        src = make_wav(self.dir / "a.wav", identical())
        make_set(self.set_path, [{"kind": "audio", "name": "T", "arrangement": [src]}])

        self.convert([1])
        self.convert([1])

        self.assertTrue((self.out_dir / "a (mono).wav").exists())
        self.assertTrue((self.out_dir / "a (mono) 2.wav").exists())
        self.assertTrue((self.dir / "song (mono).als").exists())
        self.assertTrue((self.dir / "song (mono) 2.als").exists())

    def test_same_name_different_sources(self):
        (self.dir / "x").mkdir()
        (self.dir / "y").mkdir()
        first = make_wav(self.dir / "x" / "a.wav", identical())
        second = make_wav(self.dir / "y" / "a.wav", identical())
        make_set(
            self.set_path,
            [
                {"kind": "audio", "name": "One", "arrangement": [first]},
                {"kind": "audio", "name": "Two", "arrangement": [second]},
            ],
        )

        result = self.convert([1, 2])

        one, two = self.tracks_of(result.new_set)
        self.assertEqual(one.uses[0].path, self.out_dir / "a (mono).wav")
        self.assertEqual(two.uses[0].path, self.out_dir / "a (mono) 2.wav")

    def test_outside_project_uses_absolute(self):
        src = make_wav(self.dir / "a.wav", identical())
        make_set(self.set_path, [{"kind": "audio", "name": "T", "arrangement": [src]}])
        self.out_dir = Path(self._tmp.name) / "elsewhere"

        result = self.convert([1])

        xml = als.load_set(result.new_set)
        use = als.parse_tracks(xml, self.dir)[0].uses[0]
        self.assertEqual(use.path, self.out_dir / "a (mono).wav")
        self.assertIn('<RelativePathType Value="0" />', xml[use.start : use.end])

    def test_lossy_source_becomes_float_wav(self):
        src = make_wav(
            self.dir / "a.ogg",
            np.hstack([noise(), noise()]),
            format="OGG",
            subtype="VORBIS",
        )
        make_set(self.set_path, [{"kind": "audio", "name": "T", "arrangement": [src]}])

        self.convert([1])

        info = sf.info(self.out_dir / "a (mono).wav")
        self.assertEqual((info.format, info.subtype, info.channels), ("WAV", "FLOAT", 1))

    def test_refuses_when_live_running(self):
        src = make_wav(self.dir / "a.wav", identical())
        make_set(self.set_path, [{"kind": "audio", "name": "T", "arrangement": [src]}])

        with self.assertRaises(LiveRunningError):
            self.convert([1], live_running=lambda: True)

        self.assertFalse(self.out_dir.exists())
        self.assertEqual(list(self.dir.glob("*.als")), [self.set_path])

    def test_invalid_indices_rejected_before_writing(self):
        src = make_wav(self.dir / "a.wav", identical())
        make_set(
            self.set_path,
            [
                {"kind": "audio", "name": "Frozen", "frozen": True, "arrangement": [src]},
                {"kind": "midi", "name": "Keys"},
                {"kind": "audio", "name": "Ok", "arrangement": [src]},
            ],
        )

        for indices in ([1], [2], [9], [3, 1]):
            with self.subTest(indices=indices), self.assertRaises(ValueError):
                self.convert(indices)

        self.assertFalse(self.out_dir.exists())
        self.assertEqual(list(self.dir.glob("*.als")), [self.set_path])

    def one_track_set(self):
        src = make_wav(self.dir / "a.wav", identical())
        make_set(self.set_path, [{"kind": "audio", "name": "T", "arrangement": [src]}])
        return src

    def test_duplicate_track_indices_are_deduplicated(self):
        src = make_wav(self.dir / "a.wav", identical())
        make_set(
            self.set_path,
            [{"kind": "audio", "name": "T", "arrangement": [src], "session": [src]}],
        )
        self.out_dir = Path(self._tmp.name) / "Samples" / ("x" * 120) / ("y" * 100)

        result = self.convert([1, 1])

        self.assertEqual(result.converted, 2)
        track = self.tracks_of(result.new_set)[0]
        self.assertEqual({u.path for u in track.uses}, {self.out_dir / "a (mono).wav"})

    def test_unusable_output_folder_fails_the_run(self):
        self.one_track_set()
        blocker = Path(self._tmp.name) / "blocker"
        blocker.write_text("not a folder")
        self.out_dir = blocker / "Mono"

        with self.assertRaises(OSError):
            self.convert([1])

        self.assertEqual(list(self.dir.glob("*.als")), [self.set_path])
        self.assertEqual(list(self.dir.glob("*(mono)*")), [])

    def test_write_failure_has_its_own_message(self):
        self.one_track_set()

        with mock.patch(
            "sumo.convert.audio.write_mono",
            side_effect=OSError(28, "No space left on device"),
        ):
            result = self.convert([1])

        self.assertIsNone(result.new_set)
        self.assertIn(
            ("warn", "a.wav: couldn't write the mono file (No space left on device), skipped"),
            [(e.level, e.message) for e in result.events],
        )

    def test_second_file_exists_race_is_a_write_failure(self):
        self.one_track_set()

        with mock.patch("sumo.convert.audio.write_mono", side_effect=FileExistsError()):
            result = self.convert([1])

        self.assertEqual(result.converted, 0)
        self.assertTrue(
            any("couldn't write the mono file" in e.message for e in result.events)
        )

    def test_relative_set_path_gives_absolute_result(self):
        self.one_track_set()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)

        result = convert(
            Path("song.als"), [1], Path("Samples") / "Mono", live_running=lambda: False
        )

        self.assertTrue(result.new_set.is_absolute())
        self.assertTrue(result.new_set.exists())

    def bad_and_good_track(self):
        bad = self.dir / "bad.wav"
        bad.write_bytes(bytes(range(256)) * 20)
        good = make_wav(self.dir / "a.wav", identical())
        make_set(
            self.set_path, [{"kind": "audio", "name": "T", "arrangement": [bad, good]}]
        )

    def test_unreadable_file_is_skipped_not_fatal(self):
        self.bad_and_good_track()

        result = self.convert([1])

        self.assertEqual(result.converted, 1)
        self.assertIn(
            ("warn", "bad.wav: can't read (unsupported or damaged), skipped"),
            [(e.level, e.message) for e in result.events],
        )
        self.assertTrue(result.new_set.exists())

    def test_stereo_count_ignores_unreadable(self):
        self.bad_and_good_track()

        track = self.tracks_of(self.set_path)[0]

        self.assertEqual(stereo_count(track), 1)


class TestHelpers(unittest.TestCase):
    def test_default_output_dir(self):
        self.assertEqual(
            default_output_dir(Path("C:/p/song.als")), Path("C:/p/Samples/Mono")
        )

    def test_is_inside(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            self.assertTrue(is_inside(project / "Samples" / "Mono", project))
            self.assertTrue(is_inside(project, project))
            self.assertFalse(is_inside(project.parent, project))
            self.assertFalse(is_inside(project.parent / "other", project))

    def test_free_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a (mono).wav"
            self.assertEqual(free_path(first), first)
            first.touch()
            second = Path(tmp) / "a (mono) 2.wav"
            self.assertEqual(free_path(first), second)
            second.touch()
            self.assertEqual(free_path(first), Path(tmp) / "a (mono) 3.wav")


if __name__ == "__main__":
    unittest.main()


class TestDescribeFailure(unittest.TestCase):
    def test_messages(self):
        from sumo.convert import describe_failure

        cases = [
            (LiveRunningError("x"), "Close Ableton Live first."),
            (gzip.BadGzipFile("Not a gzipped file"), "Not a valid Ableton Live set (.als)."),
            (EOFError("truncated"), "Not a valid Ableton Live set (.als)."),
            (zlib.error("bad data"), "Not a valid Ableton Live set (.als)."),
            (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"), "Not a valid Ableton Live set (.als)."),
            (ValueError("Track 9 is not an audio track"), "Track 9 is not an audio track"),
            (OSError(28, "No space left on device", "C:/p/song (mono).als"),
             "Cannot write C:/p/song (mono).als: No space left on device"),
            (OSError("boom"), "Cannot write files: OSError"),
        ]
        for error, expected in cases:
            with self.subTest(error=repr(error)):
                self.assertEqual(describe_failure(error), expected)

    def test_corrupt_set_raises_a_describable_error(self):
        from sumo.convert import describe_failure

        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "song.als"
            bad.write_bytes(b"not gzip at all")
            with self.assertRaises((OSError, EOFError, ValueError)) as caught:
                convert(bad, [1], Path(tmp) / "out", live_running=lambda: False)
            self.assertEqual(describe_failure(caught.exception), "Not a valid Ableton Live set (.als).")
