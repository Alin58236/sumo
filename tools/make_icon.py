"""Draws Sumo's logo artwork: the app icon (sumo/gui/sumo.ico) and the window's wordmark
(sumo/gui/wordmark.png).

Usage: .venv\\Scripts\\python -m tools.make_icon [path\\to\\logo-font.otf]
The logo font (default: assets/Agne-Regular.otf) is only needed to regenerate the artwork;
it is not committed or bundled.
"""

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QImage, QPainter, QPen

from sumo.gui.window import WORDMARK_HEIGHT, WORDMARK_SCALE

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FONT = ROOT / "assets" / "Agne-Regular.otf"
ICON_OUTPUT = ROOT / "sumo" / "gui" / "sumo.ico"
WORDMARK_OUTPUT = ROOT / "sumo" / "gui" / "wordmark.png"
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
LETTER_GRID = (("S", "U"), ("M", "O"))

TILE = "#1c1c1c"
EDGE = "#3f3f46"
TEXT = "#fafaf9"
WORDMARK_TEXT = "#1c1c1c"


def draw_icon(size: int, family: str) -> QImage:
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.TextAntialiasing)

    inset = max(0.5, size * 0.03)
    tile = QRectF(inset, inset, size - 2 * inset, size - 2 * inset)
    radius = size * 0.22
    painter.setPen(QPen(QColor(EDGE), max(1.0, size / 64)))
    painter.setBrush(QColor(TILE))
    painter.drawRoundedRect(tile, radius, radius)

    font = QFont(family)
    font.setPixelSize(round(size * 0.38))
    painter.setFont(font)
    painter.setPen(QColor(TEXT))
    grid = tile.adjusted(size * 0.11, size * 0.10, -size * 0.11, -size * 0.12)
    cell_width, cell_height = grid.width() / 2, grid.height() / 2
    for row, letters in enumerate(LETTER_GRID):
        for column, letter in enumerate(letters):
            cell = QRectF(grid.left() + column * cell_width, grid.top() + row * cell_height, cell_width, cell_height)
            painter.drawText(cell, Qt.AlignCenter, letter)
    painter.end()
    return image


def draw_wordmark(family: str, text: str = "Sumo") -> QImage:
    height = WORDMARK_HEIGHT * WORDMARK_SCALE
    font = QFont(family)
    font.setPixelSize(round(height * 0.82))
    metrics = QFontMetricsF(font)
    width = round(metrics.horizontalAdvance(text) + height * 0.1)

    image = QImage(width, height, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.TextAntialiasing)
    painter.setFont(font)
    painter.setPen(QColor(WORDMARK_TEXT))
    painter.drawText(QRectF(0, 0, width, height), Qt.AlignLeft | Qt.AlignVCenter, text)
    painter.end()
    return image


def _png_bytes(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


def write_ico(images: list[QImage], path: Path) -> None:
    pngs = [_png_bytes(image) for image in images]
    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = len(header) + 16 * len(pngs)
    entries = b""
    for image, png in zip(images, pngs):
        side = image.width() if image.width() < 256 else 0
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
    path.write_bytes(header + entries + b"".join(pngs))


def main(argv: list[str]) -> int:
    font_path = Path(argv[0]) if argv else DEFAULT_FONT
    app = QGuiApplication([])
    families = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(font_path)))
    if not families:
        print(f"Cannot load font: {font_path}")
        return 1
    write_ico([draw_icon(size, families[0]) for size in ICON_SIZES], ICON_OUTPUT)
    draw_wordmark(families[0]).save(str(WORDMARK_OUTPUT))
    print(f"Wrote {ICON_OUTPUT} and {WORDMARK_OUTPUT}")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
