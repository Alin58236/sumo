import ctypes
import sys

from PySide6.QtWidgets import QApplication

from sumo.gui.window import MainWindow, load_app_icon, load_fonts, load_stylesheet

APP_USER_MODEL_ID = "Sumo.StereoToMono"


def main() -> int:
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    app = QApplication(sys.argv)
    app.setApplicationName("Sumo")
    app.setWindowIcon(load_app_icon())
    load_fonts()
    app.setStyleSheet(load_stylesheet())
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
