import subprocess
import unittest

from sumo.live import is_live_running


def fake_run(stdout: str, returncode: int = 0):
    def run(*args, **kwargs):
        return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout)

    return run


def failing_run(*args, **kwargs):
    raise OSError("tasklist not found")


class IsLiveRunningTest(unittest.TestCase):
    def test_detects_live(self):
        for image in ("Ableton Live 12 Suite.exe", "Ableton Live 11 Standard.exe"):
            with self.subTest(image=image):
                stdout = f'"System","4","Services","0","144 K"\r\n"{image}","3864","Console","1","900,000 K"\r\n'
                self.assertTrue(is_live_running(fake_run(stdout)))

    def test_ignores_helpers(self):
        stdout = (
            '"Ableton Index.exe","1200","Console","1","50,000 K"\r\n'
            '"Ableton Web Connector.exe","1300","Console","1","40,000 K"\r\n'
        )
        self.assertFalse(is_live_running(fake_run(stdout)))

    def test_tasklist_failure_counts_as_running(self):
        self.assertTrue(is_live_running(failing_run))

    def test_tasklist_nonzero_counts_as_running(self):
        self.assertTrue(is_live_running(fake_run("", returncode=1)))

    def test_hides_console_window(self):
        calls = []

        def run(*args, **kwargs):
            calls.append(kwargs)
            return subprocess.CompletedProcess(args=[], returncode=0, stdout="")

        is_live_running(run)
        self.assertEqual(calls[0]["creationflags"], subprocess.CREATE_NO_WINDOW)

    def test_decodes_console_output_without_crashing(self):
        calls = []

        def run(*args, **kwargs):
            calls.append(kwargs)
            return subprocess.CompletedProcess(args=[], returncode=0, stdout="")

        is_live_running(run)
        self.assertEqual(calls[0]["encoding"], "oem")
        self.assertEqual(calls[0]["errors"], "replace")


if __name__ == "__main__":
    unittest.main()
