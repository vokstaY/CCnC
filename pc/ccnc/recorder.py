"""TEST BUILDS ONLY, not for release. Writes the timing of a cast to a file.

One CSV file per cast in "CCnC записи" on the desktop, all times are perf_counter() seconds:
K|F,arrival,capture,bytes    a video frame from the phone (K = keyframe)
S,shown,capture,smoothing ms
N,now,MHz,dBm,link Mbps,encoder fps,kbps,% waiting
L,now,kbps                   the limit sent to the phone
Q,arrival,lane,number,bytes  every packet of every lane (ccnc-net = first, ccnc-lane = second)
No picture, sound, names or addresses.
"""
import queue
import threading
import time
from pathlib import Path

from PySide6.QtCore import QStandardPaths

MAX_SECONDS = 600


class Recorder:
    def __init__(self):
        self._lines: "queue.Queue[str | None]" = queue.Queue()
        self._start = time.perf_counter()
        self._stop = threading.Event()
        desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        folder = Path(desktop or Path.home()) / "CCnC записи"
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / time.strftime("trace-%Y%m%d-%H%M%S.csv")
        threading.Thread(target=self._write, name="test-write", daemon=True).start()

    def add(self, kind: str, *values):
        if not self._stop.is_set() and time.perf_counter() - self._start < MAX_SECONDS:
            self._lines.put(",".join([kind, *(f"{v:.6f}" if isinstance(v, float) else str(v) for v in values)]))

    def stop(self):
        self._stop.set()
        self._lines.put(None)

    def _write(self):
        with open(self.path, "w", encoding="utf-8") as f:
            while (line := self._lines.get()) is not None:
                f.write(line + "\n")
