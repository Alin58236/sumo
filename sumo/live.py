import csv
import re
import subprocess
from collections.abc import Callable

_LIVE_IMAGE = re.compile(r"Ableton Live .*\.exe", re.IGNORECASE)


def is_live_running(
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> bool:
    """True if Live is running, or if that cannot be determined."""
    try:
        result = run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            encoding="oem",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except OSError:
        return True
    if result.returncode != 0:
        return True
    return any(
        row and _LIVE_IMAGE.fullmatch(row[0])
        for row in csv.reader(result.stdout.splitlines())
    )
