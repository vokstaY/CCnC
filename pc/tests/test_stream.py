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
from ccnc.i18n import tr  # noqa: E402
from ccnc.stream import StreamClient, pc_key  # noqa: E402


def run_client(seconds: float, on_frame=None, **fake_env) -> dict:
    """Подключается к имитации телефона с заданным поведением и собирает сигналы."""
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
    # 6 с больше прежнего таймаута в 5 с: человеку нужно время нажать «Разрешить»
    got = run_client(8, CCNC_FAKE_DELAY="6")
    assert got == {"waiting": 1, "name": "Тестовый телефон", "error": None}, got
    got = run_client(4, CCNC_FAKE_DELAY="2", CCNC_FAKE_REJECT="1")
    assert got["waiting"] == 1 and got["name"] is None and got["error"] == tr("err_rejected"), got


def test_last_frame_after_burst():
    """Кадры пришли разом, и экран замер: на ПК должен остаться последний кадр, а не первый."""
    last = {}
    run_client(4, on_frame=lambda img: last.update(img=img), CCNC_FAKE_BURST="1")
    img = last["img"]
    top = next(y for y in range(img.height()) if img.pixelColor(270, y).blue() > 150)
    assert abs(top - 89 * 8) <= 2, f"картинка зависла: полоса на {top}, а не на {89 * 8}"


def test_pc_key_is_stable():
    assert pc_key() == pc_key() and len(pc_key()) == 16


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
        fake.wait()


if __name__ == "__main__":
    test_end_to_end()
    test_approval()
    test_last_frame_after_burst()
    test_pc_key_is_stable()
    print("OK")
