import os
import struct
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from sumo.gui.window import WORDMARK_HEIGHT, WORDMARK_SCALE
from tools.make_icon import ICON_SIZES, draw_icon, draw_wordmark, write_ico


class TestMakeIcon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        font_file = Path(__file__).resolve().parents[1] / "sumo" / "gui" / "fonts" / "Montserrat-Regular.ttf"
        QFontDatabase.addApplicationFont(str(font_file))

    def test_icon_has_transparent_corners_and_a_dark_tile(self):
        image = draw_icon(64, "Montserrat")

        self.assertEqual(image.width(), 64)
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
        self.assertEqual(image.pixelColor(32, 6).name(), "#1c1c1c")

    def test_letters_fill_a_two_by_two_grid_without_accent(self):
        image = draw_icon(256, "Montserrat")
        half = 128

        def has_text(x0: int, y0: int) -> bool:
            return any(
                image.pixelColor(x, y).lightness() > 200
                for x in range(x0 + 20, x0 + half - 20, 2)
                for y in range(y0 + 20, y0 + half - 20, 2)
            )

        for x0, y0 in ((0, 0), (half, 0), (0, half), (half, half)):
            with self.subTest(quadrant=(x0, y0)):
                self.assertTrue(has_text(x0, y0))
        greens = [
            (x, y)
            for x in range(0, 256, 2)
            for y in range(0, 256, 2)
            if image.pixelColor(x, y).green() > image.pixelColor(x, y).red() + 40
        ]
        self.assertEqual(greens, [])

    def test_wordmark_is_dark_text_on_transparent_at_display_scale(self):
        image = draw_wordmark("Montserrat")

        self.assertEqual(image.height(), WORDMARK_HEIGHT * WORDMARK_SCALE)
        self.assertGreater(image.width(), image.height())
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
        dark = any(
            image.pixelColor(x, y).alpha() > 200 and image.pixelColor(x, y).lightness() < 60
            for x in range(0, image.width(), 2)
            for y in range(0, image.height(), 2)
        )
        self.assertTrue(dark)

    def test_ico_lists_every_size_as_png(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sumo.ico"
            write_ico([draw_icon(size, "Montserrat") for size in ICON_SIZES], path)
            data = path.read_bytes()

        reserved, kind, count = struct.unpack_from("<HHH", data, 0)
        self.assertEqual((reserved, kind, count), (0, 1, len(ICON_SIZES)))
        sizes = []
        for index in range(count):
            width, _, _, _, _, _, length, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * index)
            sizes.append(256 if width == 0 else width)
            self.assertEqual(data[offset : offset + 8], b"\x89PNG\r\n\x1a\n")
            self.assertLessEqual(offset + length, len(data))
        self.assertEqual(sizes, list(ICON_SIZES))


if __name__ == "__main__":
    unittest.main()
