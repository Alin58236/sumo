import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QLabel

from sumo.convert import Result
from sumo.gui.window import (
    CORNER_RADIUS,
    WORDMARK_HEIGHT,
    MainWindow,
    edges_at,
    load_app_icon,
    load_fonts,
    load_stylesheet,
)
from sumo.gui.worker import ConvertWorker
from tests.fixtures import make_set, make_wav


def _noise(channels: int) -> np.ndarray:
    return np.random.default_rng(1).uniform(-0.5, 0.5, (4800, channels))


class TestMainWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.project = self.tmp / "project"
        self.project.mkdir()
        mono_signal = _noise(1)
        stereo = make_wav(self.tmp / "st.wav", np.repeat(mono_signal, 2, axis=1))
        mono = make_wav(self.tmp / "mo.wav", mono_signal)
        self.set_path = make_set(
            self.project / "song.als",
            [
                {"kind": "audio", "name": "Stereo", "arrangement": [stereo]},
                {"kind": "audio", "name": "Mono", "arrangement": [mono]},
                {"kind": "audio", "name": "Frozen", "frozen": True, "arrangement": [stereo]},
            ],
        )

    def make_window(self, live_running=lambda: False) -> MainWindow:
        window = MainWindow(live_running=live_running)
        self.addCleanup(window.close)
        self.wait_for_poll(window)
        return window

    def wait_until(self, condition, timeout=5.0):
        deadline = time.monotonic() + timeout
        while not condition():
            self.assertLess(time.monotonic(), deadline, "timed out")
            self.app.processEvents()
            time.sleep(0.01)

    def wait_for_poll(self, window):
        self.wait_until(lambda: not window._polling)

    def wait_for_worker(self, window):
        self.wait_until(lambda: window._worker is None)

    def tick_first(self, window):
        window.load(self.set_path)
        item = self.child(window, "trackList").item(0)
        item.setCheckState(Qt.Checked)
        return item

    def child(self, window, name):
        return window.findChild(object, name)

    def test_builds_and_convert_disabled_when_empty(self):
        window = self.make_window()
        self.assertFalse(self.child(window, "convertButton").isEnabled())
        self.assertEqual(self.child(window, "notice").text(), "Tick at least one track.")

    def test_load_lists_tracks_and_disables_unusable(self):
        window = self.make_window()
        window.load(self.set_path)
        track_list = self.child(window, "trackList")
        self.assertEqual(track_list.count(), 3)
        enabled = [bool(track_list.item(i).flags() & Qt.ItemIsEnabled) for i in range(3)]
        self.assertEqual(enabled, [True, False, False])
        self.assertTrue(
            self.child(window, "outField").text().endswith(("Samples\\Mono", "Samples/Mono"))
        )

    def test_ticking_enables_convert(self):
        window = self.make_window()
        window.load(self.set_path)
        self.child(window, "trackList").item(0).setCheckState(Qt.Checked)
        button = self.child(window, "convertButton")
        self.assertTrue(button.isEnabled())
        self.assertEqual(button.text(), "Convert 1 clip(s)")

    def test_live_running_disables(self):
        window = self.make_window(live_running=lambda: True)
        window.load(self.set_path)
        self.child(window, "trackList").item(0).setCheckState(Qt.Checked)
        self.assertFalse(self.child(window, "convertButton").isEnabled())
        self.assertEqual(self.child(window, "notice").text(), "Close Ableton Live to convert.")

    def test_outside_warning_visibility(self):
        window = self.make_window()
        window.show()
        window.load(self.set_path)
        out_field = self.child(window, "outField")
        warning = self.child(window, "outsideWarning")
        out_field.setText(str(self.tmp / "elsewhere"))
        self.assertTrue(warning.isVisibleTo(window))
        out_field.setText(str(self.project / "Samples" / "Mono"))
        self.assertFalse(warning.isVisibleTo(window))

    def test_ui_actions_do_not_call_live_running_only_the_poll_does(self):
        state = {"running": True, "calls": 0}

        def live_running():
            state["calls"] += 1
            return state["running"]

        window = self.make_window(live_running=live_running)
        self.tick_first(window)
        calls = state["calls"]
        self.assertGreaterEqual(calls, 1)
        self.assertFalse(self.child(window, "convertButton").isEnabled())

        QTest.keyClicks(self.child(window, "outField"), "abcdefghij")
        self.child(window, "trackList").item(0).setCheckState(Qt.Unchecked)
        self.child(window, "trackList").item(0).setCheckState(Qt.Checked)
        self.assertEqual(state["calls"], calls)

        state["running"] = False
        window._poll_live()
        self.wait_for_poll(window)
        self.assertEqual(state["calls"], calls + 1)
        window.out_field.setText(str(self.project / "Samples" / "Mono"))
        self.assertTrue(self.child(window, "convertButton").isEnabled())

    def test_relative_output_resolves_against_set_folder(self):
        window = self.make_window()
        window.show()
        window.load(self.set_path)
        self.child(window, "outField").setText("relmono")
        self.assertEqual(window._output_dir(), self.project / "relmono")
        self.assertFalse(self.child(window, "outsideWarning").isVisibleTo(window))

    def test_space_toggles_current_row(self):
        window = self.make_window()
        window.show()
        window.load(self.set_path)
        track_list = self.child(window, "trackList")
        track_list.setFocus()
        track_list.setCurrentItem(track_list.item(0))
        QTest.keyClick(track_list, Qt.Key_Space)
        self.assertEqual(track_list.item(0).checkState(), Qt.Checked)
        QTest.keyClick(track_list, Qt.Key_Space)
        self.assertEqual(track_list.item(0).checkState(), Qt.Unchecked)

    def test_worker_reports_unexpected_errors(self):
        worker = ConvertWorker(self.set_path, [1], self.tmp / "out")
        failures = []
        worker.failed.connect(failures.append)
        with mock.patch("sumo.gui.worker.convert", side_effect=KeyError("x")):
            worker.run()
        self.assertEqual(failures, ["Unexpected error: 'x'"])

    def test_empty_output_shows_notice_and_disables(self):
        window = self.make_window()
        self.tick_first(window)
        self.child(window, "outField").setText("   ")
        self.assertEqual(self.child(window, "notice").text(), "Choose an output folder.")
        self.assertFalse(self.child(window, "convertButton").isEnabled())

    def test_set_without_stereo_clips_says_so(self):
        mono_only = make_set(
            self.project / "mono.als",
            [{"kind": "audio", "name": "Mono", "arrangement": [self.tmp / "mo.wav"]}],
        )
        window = self.make_window()
        window.load(mono_only)
        self.assertEqual(
            self.child(window, "notice").text(), "No stereo clips to convert in this set."
        )

    def test_custom_output_survives_loading_another_set(self):
        window = self.make_window()
        window.load(self.set_path)
        custom = str(self.tmp / "mine")
        window.out_field.setText(custom)
        window.load(self.set_path)
        self.assertEqual(window.out_field.text(), custom)
        window.out_field.setText("")
        window.load(self.set_path)
        self.assertTrue(window.out_field.text().endswith(("Samples\\Mono", "Samples/Mono")))

    def test_convert_runs_once_and_offers_open_folder(self):
        window = self.make_window()
        window.show()
        self.tick_first(window)
        button = self.child(window, "convertButton")
        button.click()
        button.click()
        self.wait_for_worker(window)
        self.assertTrue(self.child(window, "openFolderButton").isVisibleTo(window))
        self.assertTrue((self.project / "song (mono).als").exists())
        self.assertFalse((self.project / "song (mono) 2.als").exists())

    def test_failure_is_shown_in_notice(self):
        window = self.make_window()
        self.tick_first(window)
        with mock.patch("sumo.gui.worker.convert", side_effect=ValueError("boom")):
            self.child(window, "convertButton").click()
            self.wait_for_worker(window)
        self.assertEqual(self.child(window, "notice").text(), "boom")
        self.assertFalse(self.child(window, "openFolderButton").isVisibleTo(window))

    def test_close_during_conversion_waits_for_it(self):
        window = self.make_window()
        window.show()
        self.tick_first(window)
        def slow_convert(*args, **kwargs):
            time.sleep(0.2)
            return Result(new_set=None, converted=0)

        with mock.patch("sumo.gui.worker.convert", side_effect=slow_convert):
            self.child(window, "convertButton").click()
            window.close()
            self.assertTrue(window.isVisible())
            self.assertIn("will close", self.child(window, "notice").text())
            self.wait_for_worker(window)
            self.wait_until(lambda: not window.isVisible())

    def test_window_is_frameless_with_custom_title_bar(self):
        window = self.make_window()
        self.assertTrue(window.windowFlags() & Qt.FramelessWindowHint)
        self.assertEqual(window.windowTitle(), "Sumo")
        for name in ("titleBar", "minimizeButton", "closeButton"):
            self.assertIsNotNone(self.child(window, name), name)
        self.assertEqual(self.child(window, "closeButton").toolTip(), "Close")
        self.assertEqual(self.child(window, "minimizeButton").toolTip(), "Minimize")

    def test_close_button_closes_when_idle(self):
        window = self.make_window()
        window.show()
        self.child(window, "closeButton").click()
        self.assertFalse(window.isVisible())

    def test_close_button_does_not_close_during_conversion(self):
        window = self.make_window()
        window.show()
        self.tick_first(window)

        def slow_convert(*args, **kwargs):
            time.sleep(0.2)
            return Result(new_set=None, converted=0)

        with mock.patch("sumo.gui.worker.convert", side_effect=slow_convert):
            self.child(window, "convertButton").click()
            self.child(window, "closeButton").click()
            self.assertTrue(window.isVisible())
            self.wait_for_worker(window)
            self.wait_until(lambda: not window.isVisible())

    def test_minimize_button_minimizes(self):
        window = self.make_window()
        with mock.patch.object(window, "showMinimized") as show_minimized:
            self.child(window, "minimizeButton").click()
        show_minimized.assert_called_once()

    def test_pressing_title_bar_starts_system_move(self):
        window = self.make_window()
        window.show()
        handle = mock.Mock()
        with mock.patch.object(window, "windowHandle", return_value=handle):
            QTest.mousePress(self.child(window, "titleBar"), Qt.LeftButton, pos=QPoint(200, 20))
        handle.startSystemMove.assert_called_once()

    def test_edges_at_maps_borders_and_corners(self):
        size = QSize(600, 700)
        cases = {
            (300, 350): Qt.Edges(),
            (2, 350): Qt.LeftEdge,
            (598, 350): Qt.RightEdge,
            (300, 3): Qt.TopEdge,
            (300, 697): Qt.BottomEdge,
            (2, 2): Qt.LeftEdge | Qt.TopEdge,
            (598, 2): Qt.RightEdge | Qt.TopEdge,
            (2, 697): Qt.LeftEdge | Qt.BottomEdge,
            (598, 697): Qt.RightEdge | Qt.BottomEdge,
        }
        for (x, y), expected in cases.items():
            self.assertEqual(edges_at(QPoint(x, y), size), expected, (x, y))

    def test_pressing_window_edge_starts_system_resize(self):
        window = self.make_window()
        window.show()
        handle = mock.Mock()
        with mock.patch.object(window, "windowHandle", return_value=handle):
            QTest.mousePress(window, Qt.LeftButton, pos=QPoint(2, 300))
        handle.startSystemResize.assert_called_once_with(Qt.LeftEdge)

    def test_bundled_montserrat_is_the_ui_font(self):
        load_fonts()

        self.assertIn("Montserrat", QFontDatabase.families())
        self.assertIn('font-family: "Montserrat"', load_stylesheet())

    def test_heading_is_the_wordmark_image(self):
        window = self.make_window()
        heading = window.findChild(QLabel, "heading")

        self.assertFalse(heading.pixmap().isNull())
        self.assertEqual(heading.sizeHint().height(), WORDMARK_HEIGHT)
        self.assertEqual(heading.accessibleName(), "Sumo")

    def test_app_icon_is_bundled_with_all_sizes(self):
        icon = load_app_icon()

        self.assertFalse(icon.isNull())
        sizes = {size.width() for size in icon.availableSizes()}
        self.assertTrue({16, 32, 48, 256} <= sizes)

    def test_pill_is_tall_enough_for_its_corner_radius(self):
        self.app.setStyleSheet(load_stylesheet())
        self.addCleanup(self.app.setStyleSheet, "")
        window = self.make_window()
        window.load(self.set_path)
        window.show()
        self.app.processEvents()
        pill = window.track_list.itemWidget(window.track_list.item(0)).findChild(QLabel, "pill")

        self.assertGreaterEqual(pill.height(), 20)

    def test_corners_are_rounded_unless_maximized(self):
        window = self.make_window()

        self.assertTrue(window.testAttribute(Qt.WA_TranslucentBackground))
        self.assertEqual(window.corner_radius(), CORNER_RADIUS)
        with mock.patch.object(window, "isMaximized", return_value=True):
            self.assertEqual(window.corner_radius(), 0)

    def test_rounded_corner_is_transparent_and_card_is_off_white(self):
        window = self.make_window()
        image = window.grab().toImage()

        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
        center = image.pixelColor(image.width() // 2, 8)
        self.assertEqual(center.name(), "#fafaf9")


if __name__ == "__main__":
    unittest.main()
