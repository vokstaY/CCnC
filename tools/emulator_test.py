"""Casts from the real Android app in an emulator to the real PC client.

python tools/emulator_test.py <CCnC.apk>   (needs a running emulator and adb in PATH)
"""
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
from PySide6.QtCore import QCoreApplication  # noqa: E402

from ccnc import protocol as P  # noqa: E402
from ccnc.stream import StreamClient  # noqa: E402

APP = "com.ccnc.mirror"


def adb(*args: str, check=True) -> str:
    r = subprocess.run(["adb", *args], capture_output=True, text=True, timeout=120)
    if check and r.returncode:
        raise RuntimeError(f"adb {args}: {r.stdout}{r.stderr}")
    return r.stdout


def find(view_id: str) -> tuple[int, int] | None:
    """Centre of a view on the phone's screen."""
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml", check=False)
    xml = adb("shell", "cat", "/sdcard/ui.xml", check=False)
    m = re.search(rf'resource-id="{APP}:id/{view_id}"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml)
    if not m:
        return None
    x1, y1, x2, y2 = map(int, m.groups())
    return (x1 + x2) // 2, (y1 + y2) // 2


def tap(view_id: str, timeout: float = 60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if at := find(view_id):
            adb("shell", "input", "tap", str(at[0]), str(at[1]))
            return
        time.sleep(1)
    raise AssertionError(f"{view_id} is not on the screen")


def wait(what: str, condition, timeout: float = 60, each=None):
    app = QCoreApplication.instance()
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, f"timed out: {what}"
        if each:
            each()
        app.processEvents()
        time.sleep(0.05)
    print("ok:", what, flush=True)


def connect() -> tuple[StreamClient, dict]:
    got = {"asked": False, "name": None, "frames": 0, "error": None, "size": None}
    c = StreamClient("127.0.0.1", pc_name="CI computer")
    c.awaiting_approval.connect(lambda: got.update(asked=True))
    c.connected.connect(lambda name, audio: got.update(name=name))
    c.failed.connect(lambda msg: got.update(error=msg))
    c.frame_ready.connect(lambda img: got.update(frames=got["frames"] + 1, size=(img.width(), img.height())))
    c.start()
    return c, got


def server_is_up() -> bool:
    return f":{P.STREAM_PORT:04X}" in adb("shell", "cat", "/proc/net/tcp", "/proc/net/tcp6", check=False)


def move_screen():
    """The phone sends new frames only when something on its screen changes."""
    adb("shell", "input", "swipe", "500", "1500", "500", "700", "200")


def main():
    app = QCoreApplication([])  # noqa: F841
    adb("install", "-r", sys.argv[1])
    for permission in ("RECORD_AUDIO", "POST_NOTIFICATIONS"):
        adb("shell", "pm", "grant", APP, f"android.permission.{permission}", check=False)
    adb("shell", "appops", "set", APP, "PROJECT_MEDIA", "allow")  # skips the system's own question
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    tap("toggle")
    wait("the phone waits for a computer", server_is_up)
    adb("forward", f"tcp:{P.STREAM_PORT}", f"tcp:{P.STREAM_PORT}")

    with socket.create_connection(("127.0.0.1", P.STREAM_PORT), timeout=10) as s:
        s.sendall(P.build_hello("plain", bytes(P.PEER_KEY_BYTES)))
        try:
            answer = s.recv(100)
        except ConnectionError:
            answer = b""
        assert P.MAGIC not in answer, answer
    print("ok: an unencrypted connection is refused", flush=True)

    c, got = connect()
    try:
        wait("the phone asks about a new computer", lambda: got["asked"] or got["error"])
        assert got["error"] is None, got
        assert got["name"] is None
        tap("toggle")  # Allow
        wait("the picture arrives", lambda: got["frames"] >= 5 or got["error"], each=move_screen)
        assert got["error"] is None and got["name"], got
        print(got, flush=True)
    finally:
        c.stop()

    time.sleep(2)
    c, got = connect()
    try:
        wait("an allowed computer connects without a question", lambda: got["frames"] >= 1 or got["error"], each=move_screen)
        assert got["error"] is None and got["name"], got
    finally:
        c.stop()
    print("OK")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        print(adb("logcat", "-d", "-s", "CCnC:*", "AndroidRuntime:*", check=False)[-8000:])
        raise
