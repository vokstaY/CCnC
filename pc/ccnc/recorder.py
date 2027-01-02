"""TEST BUILDS ONLY, not for release. Writes the timing of a cast to a file, see also TestProbe.kt.

One CSV file per cast in "CCnC записи" on the desktop, all times are perf_counter() seconds:
K|F,arrival,capture,bytes    a video frame from the phone (K = keyframe)
S,shown,capture,smoothing ms
N,now,MHz,dBm,link Mbps,encoder fps,kbps,% waiting
L,now,kbps                   the limit sent to the phone
U,arrival,dscp,number,sent   a test packet from the phone; sent = phone's clock, us
T,sent,number                a test packet to the phone
D,arrival,text               a line from the phone
No picture, sound, names or addresses.
"""
import queue
import socket
import struct
import threading
import time
from pathlib import Path

from PySide6.QtCore import QStandardPaths

MAX_SECONDS = 600


class Recorder:
    def __init__(self, host: str):
        self._host = host
        self._lines: "queue.Queue[str | None]" = queue.Queue()
        self._start = time.perf_counter()
        self._stop = threading.Event()
        self._probing = False
        desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        folder = Path(desktop or Path.home()) / "CCnC записи"
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / time.strftime("trace-%Y%m%d-%H%M%S.csv")
        threading.Thread(target=self._write, name="test-write", daemon=True).start()

    def add(self, kind: str, *values):
        if not self._stop.is_set() and time.perf_counter() - self._start < MAX_SECONDS:
            self._lines.put(",".join([kind, *(f"{v:.6f}" if isinstance(v, float) else str(v) for v in values)]))

    def phone_lines(self, payload: bytes):
        now = time.perf_counter()
        for line in payload.decode("ascii", "replace").splitlines():
            self.add("D", now, line)
            if line.startswith("port,") and not self._probing:
                self._probing = True
                self._probe(int(line[5:]))

    def stop(self):
        self._stop.set()
        self._lines.put(None)

    def _write(self):
        with open(self.path, "w", encoding="utf-8") as f:
            while (line := self._lines.get()) is not None:
                f.write(line + "\n")

    def _probe(self, port: int):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect((self._host, port))
        s.settimeout(1)

        def send():
            n = 0
            due = time.perf_counter()
            while not self._stop.is_set():
                try:
                    self.add("T", time.perf_counter(), n)
                    s.send(struct.pack(">I", n).ljust(40, b"\0"))
                except OSError:
                    pass
                n += 1
                due = max(due + 0.02, time.perf_counter() - 0.1)
                time.sleep(max(0.0, due - time.perf_counter()))

        def receive():
            while not self._stop.is_set():
                try:
                    data = s.recv(2048)
                except OSError:
                    continue
                now = time.perf_counter()
                if len(data) >= 13:
                    self.add("U", now, *struct.unpack_from(">BIq", data))
            s.close()

        for target in (send, receive):
            threading.Thread(target=target, name="test-" + target.__name__, daemon=True).start()
