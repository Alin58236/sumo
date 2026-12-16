import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import numpy as np

from sumo import cli
from tests.fixtures import make_set, make_wav


def run(argv, live_running=lambda: False):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(argv, live_running=live_running)
    return code, out.getvalue()


class TestCli(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name) / "proj"
        self.dir.mkdir()
        self.set_path = self.dir / "song.als"
        wav = make_wav(self.dir / "a.wav", np.full((4800, 2), 0.25))
        make_set(
            self.set_path,
            [
                {"kind": "audio", "name": "Drums", "arrangement": [wav]},
                {"kind": "audio", "name": "Frozen", "frozen": True, "arrangement": [wav]},
            ],
        )

    def test_cli_converts(self):
        code, output = run([str(self.set_path), "--tracks", "1"])

        self.assertEqual(code, 0)
        self.assertTrue((self.dir / "song (mono).als").is_file())
        self.assertIn("OK   a.wav: identical L/R, kept L", output)
        self.assertIn("     New set:", output)
        self.assertEqual(output.count("identical L/R"), 1)
        self.assertTrue(output.rstrip().endswith("1 clip(s) converted"))

    def test_cli_warn_prefix(self):
        make_wav(self.dir / "b.wav", np.random.default_rng(1).uniform(-0.5, 0.5, (4800, 2)))
        make_set(
            self.set_path,
            [{"kind": "audio", "name": "Pad", "arrangement": [self.dir / "b.wav"]}],
        )

        code, output = run([str(self.set_path), "--tracks", "1"])

        self.assertEqual(code, 0)
        self.assertIn("WARN b.wav: real stereo", output)

    def test_cli_custom_out_dir(self):
        out_dir = self.dir / "elsewhere"

        code, _ = run([str(self.set_path), "--tracks", "1", "--out", str(out_dir)])

        self.assertEqual(code, 0)
        self.assertTrue((out_dir / "a (mono).wav").is_file())

    def test_cli_live_running_exit_2(self):
        code, output = run([str(self.set_path), "--tracks", "1"], live_running=lambda: True)

        self.assertEqual(code, 2)
        self.assertIn("Close Ableton Live first.", output)
        self.assertFalse((self.dir / "song (mono).als").exists())

    def test_cli_unknown_track_exit_1(self):
        code, output = run([str(self.set_path), "--tracks", "9"])

        self.assertEqual(code, 1)
        self.assertIn("Track 9 is not an audio track", output)

    def test_cli_frozen_track_exit_1(self):
        code, output = run([str(self.set_path), "--tracks", "2"])

        self.assertEqual(code, 1)
        self.assertIn("frozen", output)

    def test_cli_missing_set_exit_1(self):
        code, output = run([str(self.dir / "nope.als"), "--tracks", "1"])

        self.assertEqual(code, 1)
        self.assertIn("nope.als", output)

    def test_cli_output_folder_error_exit_1(self):
        blocker = self.dir / "blocker"
        blocker.write_text("x")

        code, output = run([str(self.set_path), "--tracks", "1", "--out", str(blocker / "sub")])

        self.assertEqual(code, 1)
        self.assertIn("Cannot write ", output)

    def test_cli_corrupt_set_exit_1(self):
        corrupt = self.dir / "corrupt.als"
        corrupt.write_bytes(b"\x1f\x8b\x08\x00 truncated")

        code, output = run([str(corrupt), "--tracks", "1"])

        self.assertEqual(code, 1)
        self.assertIn("Not a valid Ableton Live set (.als).", output)

    def test_cli_malformed_tracks_exits_2(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            run([str(self.set_path), "--tracks", "1,x"])

        self.assertEqual(ctx.exception.code, 2)

    def test_cli_nothing_to_convert_reports_zero(self):
        make_wav(self.dir / "m.wav", np.full((4800, 1), 0.25))
        make_set(
            self.set_path,
            [{"kind": "audio", "name": "Mono", "arrangement": [self.dir / "m.wav"]}],
        )

        code, output = run([str(self.set_path), "--tracks", "1"])

        self.assertEqual(code, 0)
        self.assertIn("0 clip(s) converted", output)


if __name__ == "__main__":
    unittest.main()
