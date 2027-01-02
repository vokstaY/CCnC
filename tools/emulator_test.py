"""Casts from the real Android app in an emulator to the real PC client.

python tools/emulator_test.py <CCnC.apk>   (needs a running emulator and adb in PATH)
"""
import os
import re
import socket
import subprocess
import sys
import threading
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


def screen() -> list[dict]:
    """Views on the phone's screen: id, text and centre."""
    adb("shell", "rm", "-f", "/sdcard/ui.xml")
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml", check=False)
    xml = adb("shell", "cat", "/sdcard/ui.xml", check=False)
    views = []
    for node in re.findall(r"<node [^>]*>", xml):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', node))
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", a["bounds"]))
        views.append({"id": a["resource-id"], "text": a["text"], "at": ((x1 + x2) // 2, (y1 + y2) // 2)})
    return views


def press(view: dict):
    adb("shell", "input", "tap", *map(str, view["at"]))


def answer_system_question():
    """Android 14+ asks what to share even when the app has the permission; choose the entire screen."""
    views = screen()
    one = [v for v in views if re.search(r"(one|single) app", v["text"], re.I)]
    entire = [v for v in views if re.search(r"entire screen", v["text"], re.I)]
    start = [v for v in views if v["id"] == "android:id/button1"]
    choice = entire if one and entire else one or start
    if choice and not any(v["id"].startswith(APP) for v in views):
        print("system question:", choice[0]["text"], flush=True)
        press(choice[0])
        time.sleep(1)


def keep_waiting(views: list[dict]):
    """A slow emulator may say that the launcher isn't responding, on top of our app: press Wait."""
    title = next((v["text"] for v in views if v["id"] == "android:id/alertTitle"), "")
    wait_button = [v for v in views if v["id"] == "android:id/aerr_wait"]
    if wait_button:
        assert "CCnC" not in title, title
        print("system dialog:", title, flush=True)
        press(wait_button[0])


def tap(view_id: str, timeout: float = 60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        views = screen()
        if found := [v for v in views if v["id"] == f"{APP}:id/{view_id}"]:
            press(found[0])
            return
        keep_waiting(views)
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
    got = {"asked": False, "name": None, "frames": 0, "error": None, "size": None, "sound": 0, "opus": 0}
    c = StreamClient("127.0.0.1", pc_name="CI computer")
    c.awaiting_approval.connect(lambda: got.update(asked=True))
    c.connected.connect(lambda name, audio: got.update(name=name))
    c.failed.connect(lambda msg: got.update(error=msg))
    c.frame_ready.connect(lambda img: got.update(frames=got["frames"] + 1, size=(img.width(), img.height())))
    decode = c._opus.decode

    def count(packet: bytes) -> bytes:
        pcm = decode(packet)
        got["opus"] += len(pcm)
        return pcm

    c._opus.decode = count
    c.audio.feed = lambda pcm: got.update(sound=got["sound"] + len(pcm))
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
    adb("shell", "appops", "set", APP, "PROJECT_MEDIA", "allow")  # skips the system's own question before Android 14
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    tap("toggle")
    wait("the phone waits for a computer", server_is_up, timeout=120, each=answer_system_question)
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
        wait("sound and the phone's numbers arrive", lambda: (got["sound"] > 48000 and c.phone_stats) or got["error"])
        assert got["error"] is None, got
        # The Android 10 emulator has no Opus encoder: there we check that plain sound is sent instead.
        if int(adb("shell", "getprop", "ro.build.version.sdk")) > 29:
            assert got["opus"], got
        print(got, c.phone_stats, flush=True)
    finally:
        c.stop()

    time.sleep(2)
    c, got = connect()
    try:
        wait("an allowed computer connects without a question", lambda: got["frames"] >= 1 or got["error"], each=move_screen)
        assert got["error"] is None and got["name"], got

        # Pretend that the network pauses: the PC opens a second lane, and the phone sends everything there too.
        by_lane, read, bitrate = {}, P.read_packet, c._meter.bitrate

        def read_packet(sock):
            packet = read(sock)
            by_lane.setdefault(threading.current_thread().name, []).append(packet[0])
            return packet

        def pausing():
            result = bitrate()
            c._meter.pauses = 2
            return result

        P.read_packet, c._meter.bitrate = read_packet, pausing
        wait("the second lane brings the same packets",
             lambda: len(set(by_lane.get("ccnc-net", [])) & set(by_lane.get("ccnc-lane", []))) > 100 or got["error"],
             each=move_screen)
        frames = got["frames"]
        wait("the picture goes on", lambda: got["frames"] > frames + 5 or got["error"], each=move_screen)
        assert got["error"] is None, got
    finally:
        c.stop()
    print("OK")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        print([(v["id"], v["text"]) for v in screen() if v["text"]])
        print(adb("logcat", "-d", "-s", "CCnC:*", "AndroidRuntime:*", check=False)[-8000:])
        raise
