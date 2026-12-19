"""Сквозная проверка ПК-клиента на имитации телефона (tools/fake_phone.py)."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pc"))

from PySide6.QtCore import QCoreApplication, QTimer  # noqa: E402

from ccnc.discovery import discover  # noqa: E402
from ccnc.stream import StreamClient  # noqa: E402


def test_end_to_end():
    fake = subprocess.Popen([sys.executable, str(ROOT / "tools" / "fake_phone.py"), "200"])
    try:
        time.sleep(1.5)
        devices = discover(1.0, ("127.0.0.1",))
        assert any(d.host == "127.0.0.1" for d in devices), devices

        app = QCoreApplication.instance() or QCoreApplication([])
        client = StreamClient("127.0.0.1")
        got = {"frames": 0, "name": None, "error": None}
        client.connected.connect(lambda name, audio: got.update(name=name))
        client.frame_ready.connect(lambda img: got.update(frames=got["frames"] + 1, size=(img.width(), img.height())))
        client.failed.connect(lambda msg: got.update(error=msg))
        client.start()
        QTimer.singleShot(4000, app.quit)
        app.exec()
        client.stop()

        assert got["error"] is None, got["error"]
        assert got["name"] == "Тестовый телефон"
        assert got["frames"] > 30, got
        assert got["size"] == (540, 960)
    finally:
        fake.kill()


if __name__ == "__main__":
    test_end_to_end()
    print("OK")
