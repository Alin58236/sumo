import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFontDatabase, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sumo.als import Track, load_set, parse_tracks
from sumo.convert import Result, default_output_dir, describe_failure, is_inside, stereo_count
from sumo.gui.worker import ConvertWorker
from sumo.live import is_live_running

LIVE_POLL_MS = 2000
TRACK_INDEX_ROLE = Qt.UserRole
STEREO_COUNT_ROLE = Qt.UserRole + 1
RESIZE_MARGIN = 6
CORNER_RADIUS = 12
BORDER_COLOR = "#e7e5e4"
CARD_COLOR = "#fafaf9"
WORDMARK_HEIGHT = 26
WORDMARK_SCALE = 3
RESIZE_CURSORS = {
    Qt.LeftEdge: Qt.SizeHorCursor,
    Qt.RightEdge: Qt.SizeHorCursor,
    Qt.TopEdge: Qt.SizeVerCursor,
    Qt.BottomEdge: Qt.SizeVerCursor,
    Qt.LeftEdge | Qt.TopEdge: Qt.SizeFDiagCursor,
    Qt.RightEdge | Qt.BottomEdge: Qt.SizeFDiagCursor,
    Qt.RightEdge | Qt.TopEdge: Qt.SizeBDiagCursor,
    Qt.LeftEdge | Qt.BottomEdge: Qt.SizeBDiagCursor,
}
LOG_PREFIX = {"ok": "✓", "warn": "⚠\ufe0e", "info": "→"}
LOG_COLOR = {"ok": "#15803d", "warn": "#b45309", "info": "#44403c"}


def _resource_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parents[2]))
    return base / "sumo" / "gui"


def load_stylesheet() -> str:
    return (_resource_dir() / "style.qss").read_text(encoding="utf-8")


def load_app_icon() -> QIcon:
    return QIcon(str(_resource_dir() / "sumo.ico"))


def load_wordmark() -> QPixmap:
    pixmap = QPixmap(str(_resource_dir() / "wordmark.png"))
    pixmap.setDevicePixelRatio(WORDMARK_SCALE)
    return pixmap


def load_fonts() -> None:
    for font_file in sorted((_resource_dir() / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(font_file))


def edges_at(pos: QPoint, size: QSize, margin: int = RESIZE_MARGIN) -> Qt.Edges:
    edges = Qt.Edges()
    if pos.x() < margin:
        edges |= Qt.LeftEdge
    elif pos.x() >= size.width() - margin:
        edges |= Qt.RightEdge
    if pos.y() < margin:
        edges |= Qt.TopEdge
    elif pos.y() >= size.height() - margin:
        edges |= Qt.BottomEdge
    return edges


def _repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class _LivePollSignals(QObject):
    result = Signal(bool)


class _LivePollTask(QRunnable):
    def __init__(self, check: Callable[[], bool], signals: _LivePollSignals):
        super().__init__()
        self._check = check
        self._signals = signals

    def run(self) -> None:
        try:
            running = bool(self._check())
        except Exception:
            running = True
        self._signals.result.emit(running)


class TrackRow(QWidget):
    clicked = Signal(bool)

    def __init__(self, track: Track, stereo_clips: int):
        super().__init__()
        self.setObjectName("trackRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.usable = not track.frozen and stereo_clips > 0

        self.checked = False
        self.box = QLabel()
        self.box.setObjectName("box")
        self.box.setFixedSize(18, 18)
        self.box.setAlignment(Qt.AlignCenter)
        self.box.setProperty("checked", False)
        name = QLabel(track.name)
        name.setObjectName("trackName")
        self.pill = QLabel(self._pill_text(track, stereo_clips))
        self.pill.setObjectName("pill")
        self.pill.setProperty("selected", False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.setSpacing(12)
        layout.addWidget(self.box)
        layout.addWidget(name, 1)
        layout.addWidget(self.pill, 0, Qt.AlignVCenter)

        for part in (self.box, name, self.pill):
            part.setProperty("usable", self.usable)
        self.setEnabled(self.usable)
        self.setCursor(Qt.PointingHandCursor if self.usable else Qt.ArrowCursor)

    @staticmethod
    def _pill_text(track: Track, stereo_clips: int) -> str:
        if track.frozen:
            return "frozen: unfreeze first"
        return f"{stereo_clips} stereo clip" + ("" if stereo_clips == 1 else "s")

    def set_checked(self, checked: bool) -> None:
        self.checked = checked
        self.box.setText("✓" if checked else "")
        self.box.setProperty("checked", checked)
        self.pill.setProperty("selected", checked)
        _repolish(self.box)
        _repolish(self.pill)

    def mouseReleaseEvent(self, event) -> None:
        if self.usable and event.button() == Qt.LeftButton:
            self.clicked.emit(not self.checked)
        super().mouseReleaseEvent(event)


class TitleBar(QWidget):
    def __init__(self, window: QMainWindow):
        super().__init__()
        self.setObjectName("titleBar")
        self.setAttribute(Qt.WA_StyledBackground, True)

        heading = QLabel()
        heading.setObjectName("heading")
        heading.setPixmap(load_wordmark())
        heading.setAccessibleName("Sumo")
        subtitle = QLabel("Pick tracks; clips keep every setting.")
        subtitle.setObjectName("subtitle")
        for label in (heading, subtitle):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(heading)
        titles.addWidget(subtitle)

        self.minimize_button = self._window_button(
            "minimizeButton", "\ue921", "Minimize", lambda: window.showMinimized()
        )
        self.close_button = self._window_button("closeButton", "\ue8bb", "Close", lambda: window.close())

        layout = QHBoxLayout(self)
        layout.setContentsMargins(22, 14, 12, 4)
        layout.setSpacing(2)
        layout.addLayout(titles, 1)
        layout.addWidget(self.minimize_button, 0, Qt.AlignTop)
        layout.addWidget(self.close_button, 0, Qt.AlignTop)

    @staticmethod
    def _window_button(name: str, glyph: str, tooltip: str, handler: Callable[[], None]) -> QPushButton:
        button = QPushButton(glyph)
        button.setObjectName(name)
        button.setToolTip(tooltip)
        button.setFixedSize(36, 28)
        button.setFocusPolicy(Qt.NoFocus)
        button.clicked.connect(lambda: handler())
        return button

    def mousePressEvent(self, event) -> None:
        handle = self.window().windowHandle()
        if event.button() == Qt.LeftButton and handle is not None:
            handle.startSystemMove()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return super().mouseDoubleClickEvent(event)
        window = self.window()
        window.showNormal() if window.isMaximized() else window.showMaximized()


class MainWindow(QMainWindow):
    def __init__(self, live_running: Callable[[], bool] = is_live_running):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinimizeButtonHint)
        self._live_running = live_running
        self._set_path: Path | None = None
        self._live_running_now = True
        self._polling = False
        self._close_when_done = False
        self._error = ""
        self._worker: ConvertWorker | None = None
        self._new_set: Path | None = None

        self.setWindowTitle("Sumo")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.resize(620, 720)
        self.setMinimumSize(520, 600)
        self.setContentsMargins(RESIZE_MARGIN, RESIZE_MARGIN, RESIZE_MARGIN, RESIZE_MARGIN)
        self.setMouseTracking(True)
        self._build()

        self._poll_signals = _LivePollSignals()
        self._poll_signals.result.connect(self._on_live_result)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll_live)
        self._timer.start(LIVE_POLL_MS)
        self._refresh()
        self._poll_live()

    def _poll_live(self) -> None:
        if self._polling:
            return
        self._polling = True
        self._pool.start(_LivePollTask(self._live_running, self._poll_signals))

    def _on_live_result(self, running: bool) -> None:
        self._live_running_now = running
        self._polling = False
        self._refresh()

    def _build(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(TitleBar(self))

        body = QWidget()
        root_layout.addWidget(body, 1)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(22, 14, 22, 18)
        layout.setSpacing(10)

        self.set_field = QLineEdit()
        self.set_field.setObjectName("setField")
        self.set_field.setReadOnly(True)
        self.set_field.setPlaceholderText("Choose an Ableton Live set (.als)")
        self.set_browse = self._browse_button(self._browse_set)
        layout.addLayout(self._field_row("Set", self.set_field, self.set_browse))

        self.out_field = QLineEdit()
        self.out_field.setObjectName("outField")
        self.out_field.textChanged.connect(self.out_field.setToolTip)
        self.out_field.textChanged.connect(self._refresh)
        self.out_browse = self._browse_button(self._browse_output)
        layout.addLayout(self._field_row("Output", self.out_field, self.out_browse))

        self.outside_warning = QLabel(
            "Outside the project: the set will use absolute paths and break if this folder moves."
        )
        self.outside_warning.setObjectName("outsideWarning")
        self.outside_warning.setWordWrap(True)
        self.outside_warning.hide()
        layout.addWidget(self.outside_warning)

        self.track_list = QListWidget()
        self.track_list.setObjectName("trackList")
        self.track_list.setSelectionMode(QAbstractItemView.NoSelection)
        self.track_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.track_list.setFrameShape(QListWidget.NoFrame)
        self.track_list.itemChanged.connect(self._on_item_changed)
        self.track_list.installEventFilter(self)
        layout.addSpacing(4)
        layout.addWidget(self.track_list, 1)

        self.notice = QLabel()
        self.notice.setObjectName("notice")
        layout.addWidget(self.notice)

        self.convert_button = QPushButton("Convert 0 clip(s)")
        self.convert_button.setObjectName("convertButton")
        self.convert_button.setCursor(Qt.PointingHandCursor)
        self.convert_button.clicked.connect(self._start)
        layout.addWidget(self.convert_button)

        self.open_folder_button = QPushButton("Open folder")
        self.open_folder_button.setObjectName("openFolderButton")
        self.open_folder_button.setCursor(Qt.PointingHandCursor)
        self.open_folder_button.clicked.connect(self._open_folder)
        self.open_folder_button.hide()
        layout.addWidget(self.open_folder_button)

        self.log = QListWidget()
        self.log.setObjectName("log")
        self.log.setSelectionMode(QAbstractItemView.NoSelection)
        self.log.setFocusPolicy(Qt.NoFocus)
        self.log.setFrameShape(QListWidget.NoFrame)
        self.log.setFixedHeight(130)
        self.log.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.log.setTextElideMode(Qt.ElideMiddle)
        layout.addSpacing(4)
        layout.addWidget(self.log)

        self.setCentralWidget(root)

    def _field_row(self, label: str, field: QLineEdit, button: QPushButton) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        caption = QLabel(label)
        caption.setObjectName("fieldLabel")
        caption.setFixedWidth(52)
        row.addWidget(caption)
        row.addWidget(field, 1)
        row.addWidget(button)
        return row

    def _browse_button(self, handler: Callable[[], None]) -> QPushButton:
        button = QPushButton("Browse")
        button.setObjectName("browseButton")
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(handler)
        return button

    def _browse_set(self) -> None:
        start = str(self._set_path.parent) if self._set_path else ""
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Choose a Live set", start, "Ableton Live Set (*.als)"
        )
        if chosen:
            self.load(Path(chosen))

    def _browse_output(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Choose output folder", self.out_field.text())
        if chosen:
            self._show_path(self.out_field, str(Path(chosen)))

    @staticmethod
    def _show_path(field: QLineEdit, text: str) -> None:
        field.setText(text)
        field.setToolTip(text)
        field.setCursorPosition(len(text))

    def load(self, set_path: Path) -> None:
        set_path = Path(set_path)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._load(set_path)
        finally:
            QApplication.restoreOverrideCursor()

    def _load(self, set_path: Path) -> None:
        self._error = ""
        try:
            tracks = parse_tracks(load_set(set_path), set_path.parent)
            rows = [(track, stereo_count(track)) for track in tracks]
        except Exception as exc:
            self._clear_tracks()
            self._set_path = None
            self.set_field.setText("")
            self._error = describe_failure(exc)
            self._log("warn", self._error)
            self._refresh()
            return

        current_output = self.out_field.text().strip()
        previous_default = default_output_dir(self._set_path) if self._set_path else None
        output_is_custom = bool(current_output) and (
            previous_default is None or Path(current_output) != previous_default
        )
        self._set_path = set_path
        self._show_path(self.set_field, str(set_path))
        if not output_is_custom:
            self._show_path(self.out_field, str(default_output_dir(set_path)))
        self.open_folder_button.hide()
        self._populate(rows)
        self._refresh()

    def _clear_tracks(self) -> None:
        self.track_list.blockSignals(True)
        self.track_list.clear()
        self.track_list.blockSignals(False)

    def _populate(self, rows: list[tuple[Track, int]]) -> None:
        self._clear_tracks()
        self.track_list.blockSignals(True)
        for track, stereo_clips in rows:
            row = TrackRow(track, stereo_clips)
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 46))
            item.setData(TRACK_INDEX_ROLE, track.index)
            item.setData(STEREO_COUNT_ROLE, stereo_clips)
            flags = item.flags() & ~Qt.ItemIsSelectable
            if row.usable:
                flags |= Qt.ItemIsUserCheckable | Qt.ItemIsEnabled
            else:
                flags &= ~(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            item.setFlags(flags)
            if row.usable:
                item.setCheckState(Qt.Unchecked)
            row.clicked.connect(
                lambda checked, item=item: item.setCheckState(
                    Qt.Checked if checked else Qt.Unchecked
                )
            )
            self.track_list.addItem(item)
            self.track_list.setItemWidget(item, row)
        self.track_list.blockSignals(False)

    def eventFilter(self, watched, event) -> bool:
        if (
            watched is self.track_list
            and event.type() == QEvent.KeyPress
            and event.key() in (Qt.Key_Space, Qt.Key_Select)
        ):
            item = self.track_list.currentItem()
            if item is not None and item.flags() & Qt.ItemIsEnabled:
                toggled = Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked
                item.setCheckState(toggled)
            return True
        return super().eventFilter(watched, event)

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        self._error = ""
        row = self.track_list.itemWidget(item)
        if row is not None:
            row.set_checked(item.checkState() == Qt.Checked)
        self._refresh()

    def _ticked(self) -> list[QListWidgetItem]:
        return [
            item
            for item in (self.track_list.item(i) for i in range(self.track_list.count()))
            if item.flags() & Qt.ItemIsEnabled and item.checkState() == Qt.Checked
        ]

    def _output_dir(self) -> Path:
        path = Path(self.out_field.text().strip())
        if self._set_path is not None and not path.is_absolute():
            return self._set_path.parent / path
        return path

    def _refresh(self, *_) -> None:
        busy = self._worker is not None
        ticked = self._ticked()
        clips = sum(item.data(STEREO_COUNT_ROLE) for item in ticked)
        self.convert_button.setText(f"Convert {clips} clip(s)")

        has_output = bool(self.out_field.text().strip())
        self.outside_warning.setVisible(
            self._set_path is not None
            and has_output
            and not is_inside(self._output_dir(), self._set_path.parent)
        )

        if busy and self._close_when_done:
            message, level = "Converting… Sumo will close when it's done.", "info"
        elif busy:
            message, level = "Converting…", "info"
        elif self._live_running_now:
            message, level = "Close Ableton Live to convert.", "warn"
        elif self._error:
            message, level = self._error, "warn"
        elif self._set_path is not None and not has_output:
            message, level = "Choose an output folder.", "warn"
        elif self._set_path is not None and not self._has_tickable():
            message, level = "No stereo clips to convert in this set.", "info"
        elif not ticked:
            message, level = "Tick at least one track.", "info"
        else:
            message, level = "", "info"
        self.notice.setText(message)
        self.notice.setProperty("level", level)
        _repolish(self.notice)

        self.convert_button.setEnabled(
            not busy and bool(ticked) and not self._live_running_now and has_output
        )
        for widget in (self.track_list, self.out_field, self.set_browse, self.out_browse):
            widget.setEnabled(not busy)

    def _has_tickable(self) -> bool:
        return any(
            self.track_list.item(i).flags() & Qt.ItemIsEnabled
            for i in range(self.track_list.count())
        )

    def _log(self, level: str, message: str) -> None:
        item = QListWidgetItem(f"{LOG_PREFIX[level]} {message}")
        item.setForeground(QBrush(QColor(LOG_COLOR[level])))
        item.setToolTip(message)
        self.log.addItem(item)
        self.log.scrollToBottom()

    def _start(self) -> None:
        if self._set_path is None or self._worker is not None:
            return
        indices = [item.data(TRACK_INDEX_ROLE) for item in self._ticked()]
        self.log.clear()
        self._error = ""
        self.open_folder_button.hide()
        self._new_set = None
        worker = ConvertWorker(
            self._set_path, indices, self._output_dir(), live_running=self._live_running
        )
        worker.event.connect(self._log)
        worker.done.connect(self._on_done)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(self._on_finished)
        self._worker = worker
        self._refresh()
        worker.start()

    def _on_done(self, result: Result) -> None:
        self._new_set = result.new_set
        self.open_folder_button.setVisible(result.new_set is not None)

    def _on_failed(self, message: str) -> None:
        self._error = message
        self._log("warn", message)

    def _on_finished(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
        self._refresh()
        if self._close_when_done:
            self.close()

    def _open_folder(self) -> None:
        if self._new_set is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._new_set.parent)))

    def corner_radius(self) -> int:
        return 0 if self.isMaximized() else CORNER_RADIUS

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(BORDER_COLOR), 1))
        painter.setBrush(QColor(CARD_COLOR))
        radius = self.corner_radius()
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.WindowStateChange:
            self.update()
        super().changeEvent(event)

    def mousePressEvent(self, event) -> None:
        edges = self._resize_edges(event.position().toPoint())
        handle = self.windowHandle()
        if event.button() == Qt.LeftButton and edges and handle is not None:
            handle.startSystemResize(edges)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        cursor = RESIZE_CURSORS.get(self._resize_edges(event.position().toPoint()))
        if cursor is None:
            self.unsetCursor()
        else:
            self.setCursor(cursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self.unsetCursor()
        super().leaveEvent(event)

    def _resize_edges(self, pos: QPoint) -> Qt.Edges:
        if self.isMaximized():
            return Qt.Edges()
        return edges_at(pos, self.size())

    def closeEvent(self, event) -> None:
        if self._worker is not None:
            self._close_when_done = True
            self._refresh()
            event.ignore()
            return
        self._timer.stop()
        self._pool.waitForDone()
        super().closeEvent(event)
