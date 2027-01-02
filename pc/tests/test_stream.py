"""End-to-end test of the PC client against a simulated phone (tools/fake_phone.py)."""
import os
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "pc"), str(ROOT / "tools")]

import numpy as np  # noqa: E402
from PySide6.QtCore import QCoreApplication, Qt, QTimer  # noqa: E402

from ccnc import protocol as P  # noqa: E402
from ccnc.discovery import discover  # noqa: E402
from ccnc.i18n import tr  # noqa: E402
from ccnc.stream import NetworkMeter, Pacer, StreamClient, pc_key  # noqa: E402


def run_client(seconds: float, on_frame=None, **fake_env) -> dict:
    """Connects to a simulated phone with the given behaviour and collects the signals."""
    env = {**os.environ, **fake_env}
    fake = subprocess.Popen([sys.executable, str(ROOT / "tools" / "fake_phone.py")], env=env)
    try:
        time.sleep(1.5)
        app = QCoreApplication.instance() or QCoreApplication([])
        client = StreamClient("127.0.0.1")
        got = {"waiting": 0, "name": None, "error": None}
        client.awaiting_approval.connect(lambda: got.update(waiting=got["waiting"] + 1))
        client.connected.connect(lambda name, audio: got.update(name=name))
        client.failed.connect(lambda msg: got.update(error=msg))
        if on_frame:
            client.frame_ready.connect(on_frame)
        client.start()
        QTimer.singleShot(int(seconds * 1000), app.quit)
        app.exec()
        client.stop()
        return got
    finally:
        fake.kill()
        fake.wait()


def test_approval():
    # 6 s is longer than the old 5 s timeout: a person needs time to tap Allow
    got = run_client(8, CCNC_FAKE_DELAY="6")
    assert got == {"waiting": 1, "name": "Test phone", "error": None}, got
    got = run_client(4, CCNC_FAKE_DELAY="2", CCNC_FAKE_REJECT="1")
    assert got["waiting"] == 1 and got["name"] is None and got["error"] == tr("err_rejected"), got


def test_last_frame_after_burst():
    """Frames arrived at once and the screen froze: the PC must end up on the last frame, not the first."""
    last = {}
    run_client(4, on_frame=lambda img: last.update(img=img), CCNC_FAKE_BURST="1")
    img = last["img"]
    top = next(y for y in range(img.height()) if img.pixelColor(270, y).blue() > 150)
    assert abs(top - 89 * 8) <= 2, f"the picture froze: the stripe is at {top}, not at {89 * 8}"


def test_pacer():
    """Frames that arrive in bunches are shown evenly, and a 120 Hz screen gives every second frame."""
    pacer, shown = Pacer(), []
    for i in range(600):
        pts = 5000 + i / 60
        arrival = i // 3 * 3 / 60 + 2 / 60  # three at a time
        pacer.arrived(arrival, pts)
        shown.append(max(arrival, pacer.due(pts)))
    steps = [b - a for a, b in zip(shown[60:], shown[61:])]
    assert max(steps) < 0.019 and min(steps) > 0.014, (min(steps), max(steps))
    assert pacer.delay < 0.05, pacer.delay

    pacer = Pacer()
    assert [pacer.wanted(1 + i / 120) for i in range(6)] == [True, False] * 3
    assert all(pacer.wanted(2 + i / 90) for i in range(6))
    pacer.refresh_rate = 120
    assert all(pacer.wanted(3 + i / 120) for i in range(6))
    steady = Pacer()
    for i in range(300):
        steady.arrived(i / 60, i / 60)
        steady.due(i / 60)
    assert steady.delay < 0.001, steady.delay
    for i in range(300, 600):  # nothing arrives for 0.4 s: too long to hide, so hardly any delay afterwards
        steady.arrived(5.4 if 300 <= i < 324 else i / 60, i / 60)
        steady.due(i / 60)
        assert steady.delay < 0.04, (i, steady.delay)


def test_network_meter():
    """No limit on a good network; when it pauses twice a second, the picture may take a third of its speed."""
    def measure(speed: float, pauses: list[float]) -> int:
        meter, free = NetworkMeter(), 0.0
        for i in range(600):
            pts, size = i / 60, 5_000_000 / 8 / 60
            free = max(free, pts)
            for start in pauses:
                if start <= free < start + 0.11:
                    free = start + 0.11
            free += size * 8 / speed
            meter.arrived(free, 7000 + pts, int(size))
        return meter.bitrate()

    assert measure(100e6, []) == 0
    assert measure(100e6, [7.0]) == 0
    limit = measure(10e6, [i / 2 for i in range(20)])
    assert 2_500_000 < limit < 4_500_000, limit


def test_second_lane(refuse: bool = False):
    """Each connection stands still for 0.11 s twice a second. With two of them the picture never stops."""
    from fake_phone import tls_context

    frames, tls = 300, tls_context()
    srv = socket.create_server(("127.0.0.1", 0))
    start = time.perf_counter() + 0.5

    def phone(lane: int):
        conn = tls.wrap_socket(srv.accept()[0], server_side=True)
        hello = conn.recv(1000)
        assert hello[7 + 2 + P.PEER_KEY_BYTES] == lane, hello
        if lane == 0:
            threading.Thread(target=phone, args=(1,), daemon=True).start()
            conn.sendall(P.MAGIC + struct.pack(">BH", P.VERSION, 1) + b"x" + b"\0")
        elif refuse:
            conn.close()
            return
        first = max(0, int((time.perf_counter() - start) * 60))  # the second lane joins in the middle
        for i in range(first, frames):
            due = start + i / 60
            phase = (due + lane * 0.25) % 0.5
            time.sleep(max(0.0, due + max(0.0, 0.11 - phase) - time.perf_counter()))
            conn.sendall(P.PACKET_HEADER.pack(i, P.TYPE_VIDEO_FRAME, int(due * 1e6), 3000) + bytes(3000))
        time.sleep(0.5)
        conn.close()

    threading.Thread(target=phone, args=(0,), daemon=True).start()
    client = StreamClient("127.0.0.1", srv.getsockname()[1], pc_name="pc")
    seen, arrived = [], client._meter.arrived
    client._meter.arrived = lambda now, pts, size: (seen.append((now, round((pts - start) * 60))), arrived(now, pts, size))
    done = threading.Event()
    client.disconnected.connect(done.set, Qt.ConnectionType.DirectConnection)
    client.start()
    done.wait(10)
    client.stop()
    srv.close()
    numbers = [i for _, i in seen]
    assert numbers == list(range(frames)), ("every frame once and in order", len(numbers), numbers[:3], numbers[-3:])
    pauses = [b - a for (a, _), (b, i) in zip(seen, seen[1:]) if b - a > 0.07 and i > 150]
    assert len(pauses) >= 3 if refuse else not pauses, pauses


def test_pc_key_is_stable():
    assert pc_key() == pc_key() and len(pc_key()) == 16


def test_connection_is_encrypted():
    """The PC says nothing readable before TLS, and names an outdated phone app as the cause."""
    seen = bytearray()
    srv = socket.create_server(("127.0.0.1", 0))

    def old_phone():  # versions before 1.0.0 hang up on anything but their own greeting
        conn, _ = srv.accept()
        seen.extend(conn.recv(4096))
        conn.close()

    threading.Thread(target=old_phone, daemon=True).start()
    app = QCoreApplication.instance() or QCoreApplication([])
    client = StreamClient("127.0.0.1", srv.getsockname()[1], pc_name="SecretPcName")
    errors = []
    client.failed.connect(errors.append)
    client.failed.connect(app.quit)
    client.start()
    QTimer.singleShot(5000, app.quit)
    app.exec()
    client.stop()
    srv.close()
    assert seen[0] == 0x16 and b"SecretPcName" not in seen and P.MAGIC not in seen, bytes(seen)
    assert len(errors) == 1 and errors[0] == tr("err_version"), errors


def test_key_differs_for_every_phone():
    keys = {P.peer_key(pc_key(), cert) for cert in (b"phone", b"impostor")}
    assert len(keys) == 2 and all(len(k) == P.PEER_KEY_BYTES for k in keys) and pc_key() not in keys


def test_end_to_end():
    fake = subprocess.Popen([sys.executable, str(ROOT / "tools" / "fake_phone.py"), "200"])
    try:
        time.sleep(1.5)
        devices = discover(1.0, ("127.0.0.1",))
        assert any(d.host == "127.0.0.1" for d in devices), devices

        app = QCoreApplication.instance() or QCoreApplication([])
        client = StreamClient("127.0.0.1")
        got = {"frames": 0, "name": None, "error": None, "stats": ""}
        sound = bytearray()
        client.audio.feed = sound.extend
        client.stats.connect(lambda text: got.update(stats=text))
        client.connected.connect(lambda name, audio: got.update(name=name))
        client.frame_ready.connect(lambda img: got.update(frames=got["frames"] + 1, size=(img.width(), img.height())))
        client.failed.connect(lambda msg: got.update(error=msg))
        client.start()
        QTimer.singleShot(4000, app.quit)
        app.exec()
        client.stop()

        assert got["error"] is None, got["error"]
        assert got["name"] == "Test phone"
        assert got["frames"] > 30, got
        assert got["size"] == (540, 960)
        assert "5.2 GHz, -55 dBm" in got["stats"], got["stats"]
        pcm = np.frombuffer(bytes(sound), "<i2").reshape(-1, 2)[4800:52800]
        assert len(pcm) == 48000 and (pcm[:, 0] == pcm[:, 1]).mean() > 0.9, pcm.shape
        assert np.abs(np.fft.rfft(pcm[:, 0])).argmax() == 440 and 2000 < np.abs(pcm).max() < 4500
    finally:
        fake.kill()
        fake.wait()


if __name__ == "__main__":
    test_end_to_end()
    test_approval()
    test_last_frame_after_burst()
    test_pacer()
    test_network_meter()
    test_second_lane()
    test_second_lane(refuse=True)
    test_pc_key_is_stable()
    test_connection_is_encrypted()
    test_key_differs_for_every_phone()
    print("OK")
