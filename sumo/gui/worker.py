from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from sumo.convert import FAILURES, convert, describe_failure
from sumo.live import is_live_running


class ConvertWorker(QThread):
    event = Signal(str, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        set_path: Path,
        track_indices: list[int],
        out_dir: Path,
        live_running: Callable[[], bool] = is_live_running,
    ):
        super().__init__()
        self._set_path = set_path
        self._track_indices = track_indices
        self._out_dir = out_dir
        self._live_running = live_running

    def run(self) -> None:
        try:
            result = convert(
                self._set_path,
                self._track_indices,
                self._out_dir,
                on_event=lambda e: self.event.emit(e.level, e.message),
                live_running=self._live_running,
            )
        except FAILURES as exc:
            self.failed.emit(describe_failure(exc))
        except Exception as exc:
            self.failed.emit(f"Unexpected error: {exc}")
        else:
            self.done.emit(result)
