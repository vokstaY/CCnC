"""Is motion smooth? A simulated 120 Hz phone scrolls at 1080p, and we time the frames that the window paints.

python pc/tests/test_smooth.py           the PC program; starts the phone by itself
python pc/tests/test_smooth.py phone     the phone
"""
import os
import random
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time
from fractions import Fraction
from pathlib import Path

if sys.platform != "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [os.environ.get("CCNC_PC", str(ROOT / "pc")), str(ROOT / "tools")]

import av  # noqa: E402
import numpy as np  # noqa: E402

from ccnc import protocol as P  # noqa: E402

W, H, SECONDS, PORT = 872, 1920, 6, 27199
FPS = int(os.environ.get("CCNC_PHONE_FPS", 120))
BITS, CELL = 12, 64  # the frame number is drawn as black and white cells at the top


def clip() -> list[tuple[bool, bytes]]:
    enc = av.CodecContext.create("libx264", "w")
    enc.width, enc.height, enc.pix_fmt, enc.time_base = W, H, "yuv420p", Fraction(1, FPS)
    enc.bit_rate = 15_000_000
    enc.options = {"tune": "zerolatency", "preset": "veryfast", "g": "360", "x264-params": "sliced-threads=0"}
    rnd = np.random.default_rng(0)
    page = rnd.integers(0, 255, (H // 4, W // 8, 3), np.uint8).repeat(8, 0).repeat(8, 1)
    packets = []
    for i in range(FPS * SECONDS):
        y = i * 840 // FPS % H
        img = page[y:y + H].copy()
        for bit in range(BITS):
            img[:CELL, bit * CELL:(bit + 1) * CELL] = 255 * (i >> bit & 1)
        frame = av.VideoFrame.from_ndarray(img, format="rgb24")
        frame.pts = i
        packets += [(p.is_keyframe, bytes(p)) for p in enc.encode(frame)]
    return packets


def phone():
    from fake_phone import tls_context

    packets, tls = clip(), tls_context()
    server = socket.create_server(("127.0.0.1", PORT))
    print("ready", flush=True)
    conn, _ = server.accept()
    conn = tls.wrap_socket(conn, server_side=True)
    conn.recv(1000)
    conn.sendall(P.MAGIC + struct.pack(">BH", P.VERSION, 1) + b"x" + b"\0")
    rnd, start = random.Random(1), time.perf_counter() + 0.3
    for i, (key, data) in enumerate(packets):
        delay = rnd.uniform(0, 0.012)  # Wi-Fi
        time.sleep(max(0.0, start + i / FPS + delay - time.perf_counter()))
        kind = P.TYPE_VIDEO_KEYFRAME if key else P.TYPE_VIDEO_FRAME
        conn.sendall(P.PACKET_HEADER.pack(kind, 10**9 + i * 10**6 // FPS, len(data)) + data)
    time.sleep(0.5)
    conn.close()


def test_smooth():
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from ccnc.app import VideoView
    from ccnc.stream import StreamClient

    process = subprocess.Popen([sys.executable, sys.argv[0], "phone"], stdout=subprocess.PIPE, text=True)
    assert process.stdout.readline().strip() == "ready"
    app = QApplication.instance() or QApplication([])
    painted = {}

    class View(VideoView):
        def paintEvent(self, event):
            super().paintEvent(event)
            if self._image is not None:
                cells = [self._image.pixelColor(b * CELL + CELL // 2, CELL // 2).red() > 128 for b in range(BITS)]
                painted.setdefault(sum(c << b for b, c in enumerate(cells)), time.perf_counter())

    view = View()
    view.resize(1000, 900)
    view.show()
    client = StreamClient("127.0.0.1", PORT)
    client.frame_ready.connect(view.set_image)
    client.stats.connect(lambda text: print("  ", text))
    client.disconnected.connect(app.quit)
    QTimer.singleShot((SECONDS + 6) * 1000, app.quit)
    rate = float(os.environ.get("CCNC_REFRESH_RATE", 60))
    if hasattr(client, "set_refresh_rate"):
        client.set_refresh_rate(rate)
    client.start()
    app.exec()
    client.stop()
    process.kill()

    numbers = sorted(n for n in painted if n > FPS)  # skip the first second
    fps = len(numbers) / (SECONDS - 1)
    # On an even display every frame appears as long after the previous one as it was captured after it.
    errors = sorted(abs(painted[b] - painted[a] - (b - a) / FPS) * 1000 for a, b in zip(numbers, numbers[1:]))
    steps = sorted((painted[b] - painted[a]) * 1000 for a, b in zip(numbers, numbers[1:]))
    print(f"{fps:.0f} fps, step median {steps[len(steps) // 2]:.0f} ms, 95% under {steps[len(steps) * 95 // 100]:.0f} ms; "
          f"unevenness mean {statistics.mean(errors):.1f} ms, 95% under {errors[len(errors) * 95 // 100]:.1f} ms", flush=True)
    return fps / min(rate, FPS), statistics.mean(errors)


if __name__ == "__main__":
    if sys.argv[1:] == ["phone"]:
        phone()
    else:
        if x := os.environ.get("CCNC_SWITCH"):
            sys.setswitchinterval(float(x))
        t = time.perf_counter()
        for _ in range(40):
            threading.Event().wait(0.005)
        print(f"Event.wait(5 ms) takes {(time.perf_counter() - t) / 40 * 1000:.1f} ms")
        share, unevenness = test_smooth()
        if not os.environ.get("CCNC_MEASURE_ONLY"):
            assert share > 0.85 and unevenness < 4
            print("OK")
