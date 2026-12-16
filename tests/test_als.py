import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sumo.als import NewRef, load_set, parse_tracks, repoint, save_set
from tests.fixtures import make_set


class _FailingFile:
    def __init__(self, path):
        Path(path).write_bytes(b"")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def close(self):
        pass

    def write(self, data):
        raise OSError("disk full")


class TestParseTracks(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def parse(self, tracks):
        set_path = make_set(self.dir / "song.als", tracks)
        xml = load_set(set_path)
        return xml, parse_tracks(xml, self.dir)

    def test_lists_only_audio_tracks_with_live_numbering(self):
        _, tracks = self.parse(
            [
                {"kind": "midi", "name": "Keys"},
                {"kind": "audio", "name": "Gtr"},
                {"kind": "group", "name": "Bus"},
                {"kind": "audio", "name": "Vox"},
                {"kind": "return", "name": "A-Hall"},
            ]
        )
        self.assertEqual([(t.index, t.name) for t in tracks], [(2, "Gtr"), (4, "Vox")])

    def test_finds_arrangement_session_and_take_lane_clips(self):
        a, s, t = (Path(f"C:/x/{n}.wav") for n in "ast")
        _, tracks = self.parse(
            [
                {
                    "kind": "audio",
                    "name": "Gtr",
                    "arrangement": [a],
                    "session": [s],
                    "take_lanes": [t],
                }
            ]
        )
        self.assertEqual(len(tracks[0].uses), 3)
        self.assertEqual({u.path for u in tracks[0].uses}, {a, s, t})

    def test_ignores_freeze_sequencer_clips_and_reports_frozen(self):
        a, f = Path("C:/x/a.wav"), Path("C:/x/f.wav")
        _, tracks = self.parse(
            [
                {
                    "kind": "audio",
                    "name": "Gtr",
                    "frozen": True,
                    "arrangement": [a],
                    "freeze": [f],
                }
            ]
        )
        self.assertIs(tracks[0].frozen, True)
        self.assertEqual([u.path for u in tracks[0].uses], [a])

    def test_unescapes_paths(self):
        p = Path("C:/x/Tips & Tricks/ș ă's.wav")
        _, tracks = self.parse([{"kind": "audio", "name": "Gtr", "arrangement": [p]}])
        self.assertEqual(tracks[0].uses[0].path, p)

    def test_resolves_relative_when_absolute_missing(self):
        target = self.dir / "Samples" / "Recorded" / "a.wav"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"")
        _, tracks = self.parse(
            [
                {
                    "kind": "audio",
                    "name": "Gtr",
                    "arrangement": [(Path("D:/gone/a.wav"), "Samples/Recorded/a.wav")],
                }
            ]
        )
        self.assertEqual(tracks[0].uses[0].path, self.dir / "Samples/Recorded/a.wav")

    def test_empty_path_falls_back_to_relative(self):
        target = self.dir / "Samples" / "a.wav"
        target.parent.mkdir()
        target.write_bytes(b"")
        _, tracks = self.parse(
            [{"kind": "audio", "name": "Gtr", "arrangement": [("", "Samples/a.wav")]}]
        )
        self.assertEqual(tracks[0].uses[0].path, self.dir / "Samples/a.wav")

    def test_prefers_project_relative_over_stale_absolute(self):
        relative = self.dir / "Samples" / "a.wav"
        relative.parent.mkdir()
        relative.write_bytes(b"")
        stale = self.dir / "old" / "a.wav"
        stale.parent.mkdir()
        stale.write_bytes(b"")
        _, tracks = self.parse(
            [{"kind": "audio", "name": "Gtr", "arrangement": [(stale, "Samples/a.wav")]}]
        )
        self.assertEqual(tracks[0].uses[0].path, relative)

    def test_directory_is_not_a_file(self):
        folder = self.dir / "folder"
        folder.mkdir()
        _, tracks = self.parse(
            [{"kind": "audio", "name": "Gtr", "arrangement": [(folder, "Samples/nope.wav")]}]
        )
        self.assertFalse(tracks[0].uses[0].path.is_file())

    def test_ignores_source_context_file_ref(self):
        outer = Path("C:/x/outer.wav")
        _, tracks = self.parse(
            [
                {
                    "kind": "audio",
                    "name": "Gtr",
                    "arrangement": [outer],
                    "source_context": "C:/x/original.wav",
                }
            ]
        )
        self.assertEqual(tracks[0].uses[0].path, outer)

    def test_span_is_the_sampleref(self):
        xml, tracks = self.parse(
            [{"kind": "audio", "name": "Gtr", "arrangement": [Path("C:/x/a.wav")]}]
        )
        use = tracks[0].uses[0]
        self.assertTrue(xml[use.start : use.end].startswith("<SampleRef>"))
        self.assertTrue(xml[use.start : use.end].endswith("</SampleRef>"))

    def test_load_keeps_crlf(self):
        p = make_set(self.dir / "song.als", [{"kind": "audio", "name": "Gtr"}])
        self.assertIn("\r\n", load_set(p))


class TestRepoint(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def load(self, tracks):
        set_path = make_set(self.dir / "song.als", tracks)
        xml = load_set(set_path)
        return xml, parse_tracks(xml, self.dir)

    def one_use(self, **extra):
        xml, tracks = self.load(
            [
                {
                    "kind": "audio",
                    "name": "Gtr",
                    "arrangement": [Path("C:/x/a.wav")],
                    **extra,
                }
            ]
        )
        return xml, tracks[0].uses[0]

    def test_no_edits_round_trips_byte_identical(self):
        xml, _ = self.one_use()
        self.assertEqual(repoint(xml, []), xml)
        out = self.dir / "out.als"
        save_set(out, xml)
        self.assertEqual(load_set(out), xml)

    def test_repoints_inside_project(self):
        xml, use = self.one_use()
        new_path = self.dir / "Samples" / "Mono" / "a (mono).wav"
        new_path.parent.mkdir(parents=True)
        new_path.write_bytes(b"")
        ref = NewRef(new_path, "Samples/Mono/a (mono).wav", 123, 1790000000)
        edited = repoint(xml, [(use, ref)])
        reparsed = parse_tracks(edited, self.dir)[0].uses[0]
        self.assertEqual(reparsed.path, new_path)
        sample_ref = edited[reparsed.start : reparsed.end]
        for expected in (
            '<RelativePathType Value="3" />',
            '<RelativePath Value="Samples/Mono/a (mono).wav" />',
            '<OriginalFileSize Value="123" />',
            '<OriginalCrc Value="0" />',
            '<LastModDate Value="1790000000" />',
            '<DefaultDuration Value="18913754" />',
            '<DefaultSampleRate Value="48000" />',
        ):
            self.assertIn(expected, sample_ref)

    def test_repoints_outside_project(self):
        xml, use = self.one_use()
        ref = NewRef(Path("E:/mono/a (mono).wav"), None, 5, 1790000000)
        edited = repoint(xml, [(use, ref)])
        reparsed = parse_tracks(edited, self.dir)[0].uses[0]
        sample_ref = edited[reparsed.start : reparsed.end]
        self.assertIn('<RelativePathType Value="0" />', sample_ref)
        self.assertIn('<RelativePath Value="" />', sample_ref)
        self.assertIn('<Path Value="E:/mono/a (mono).wav" />', sample_ref)

    def test_escapes_written_paths(self):
        xml, use = self.one_use()
        new_path = Path("C:/x/Tips & Tricks/a (mono).wav")
        edited = repoint(xml, [(use, NewRef(new_path, None, 1, 1))])
        self.assertIn("Tips &amp; Tricks", edited)
        self.assertEqual(parse_tracks(edited, self.dir)[0].uses[0].path, new_path)

    def test_only_edited_spans_change(self):
        xml, tracks = self.load(
            [
                {
                    "kind": "audio",
                    "name": "Gtr",
                    "arrangement": [Path("C:/x/a.wav"), Path("C:/x/b.wav")],
                }
            ]
        )
        _, second = tracks[0].uses
        edited = repoint(xml, [(second, NewRef(Path("C:/x/b (mono).wav"), None, 1, 1))])
        self.assertEqual(edited[: second.start], xml[: second.start])
        self.assertEqual(edited[len(edited) - len(xml) + second.end :], xml[second.end :])

    def test_edits_apply_in_any_order(self):
        xml, tracks = self.load(
            [
                {
                    "kind": "audio",
                    "name": "Gtr",
                    "arrangement": [Path("C:/x/a.wav"), Path("C:/x/b.wav")],
                }
            ]
        )
        first, second = tracks[0].uses
        new_a, new_b = Path("C:/x/a (mono).wav"), Path("C:/x/b (mono).wav")
        edited = repoint(
            xml,
            [(first, NewRef(new_a, None, 1, 1)), (second, NewRef(new_b, None, 1, 1))],
        )
        paths = [u.path for u in parse_tracks(edited, self.dir)[0].uses]
        self.assertEqual(paths, [new_a, new_b])

    def test_nested_source_context_untouched(self):
        xml, use = self.one_use(source_context="C:/x/original.wav")
        span = xml[use.start : use.end]
        nested = span[span.index("<SourceContext>") : span.index("</SourceContext>")]
        self.assertIn('<FileRef Id="0">', nested)
        edited = repoint(xml, [(use, NewRef(Path("C:/x/a (mono).wav"), None, 9, 77))])
        new_span = edited[use.start : use.end + len(edited) - len(xml)]
        self.assertIn(nested, new_span)
        self.assertEqual(new_span.count("<FileRef>"), 1)
        self.assertEqual(new_span.count('<Path Value="C:/x/original.wav" />'), 1)
        self.assertIn('<Path Value="C:/x/a (mono).wav" />', new_span)
        self.assertIn('<LastModDate Value="77" />', new_span)
        self.assertIn('<OriginalFileSize Value="1" />', nested)
        self.assertIn('<OriginalCrc Value="2" />', nested)

    def test_save_refuses_to_overwrite(self):
        xml, _ = self.one_use()
        out = self.dir / "out.als"
        out.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            save_set(out, xml)
        self.assertEqual(out.read_bytes(), b"keep")

    def test_save_failure_leaves_no_file(self):
        out = self.dir / "out.als"
        with self.assertRaises(UnicodeEncodeError):
            save_set(out, "\udc80")
        self.assertFalse(out.exists())

    def test_save_write_failure_removes_partial_file(self):
        out = self.dir / "out.als"
        with mock.patch("sumo.als.gzip.compress", return_value=b"x"), mock.patch(
            "builtins.open", side_effect=lambda p, m: _FailingFile(p)
        ):
            with self.assertRaises(OSError):
                save_set(out, "<a/>")
        self.assertFalse(out.exists())

    def test_save_is_deterministic(self):
        xml, _ = self.one_use()
        a, b = self.dir / "a.als", self.dir / "b.als"
        save_set(a, xml)
        save_set(b, xml)
        self.assertEqual(a.read_bytes(), b.read_bytes())

    def test_missing_target_tag_raises(self):
        xml, use = self.one_use()
        broken = xml.replace('<OriginalCrc Value="33254" />', "")
        ref = NewRef(Path("C:/x/a (mono).wav"), None, 1, 1)
        with self.assertRaises(ValueError):
            repoint(broken, [(use, ref)])

    def test_backslash_relative_is_written_with_slashes(self):
        xml, use = self.one_use()
        ref = NewRef(Path("C:/x/a.wav"), "Samples\\Mono\\a.wav", 1, 1)
        self.assertIn(
            '<RelativePath Value="Samples/Mono/a.wav" />', repoint(xml, [(use, ref)])
        )

    def test_escapes_quotes_ampersands_and_unicode(self):
        xml, use = self.one_use()
        new_path = Path("C:\\x\\Tips & \"q\" 'a' ș ă.wav")
        edited = repoint(xml, [(use, NewRef(new_path, None, 1, 1))])
        self.assertIn("C:/x/Tips &amp; &quot;q&quot; 'a' ș ă.wav", edited)
        self.assertEqual(parse_tracks(edited, self.dir)[0].uses[0].path, new_path)


if __name__ == "__main__":
    unittest.main()
