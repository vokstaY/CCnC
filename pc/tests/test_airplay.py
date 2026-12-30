"""AirPlay receiver test: UxPlay starts, announces itself on the network and stops.

Needs a built uxplay (the CCNC_UXPLAY variable, the pc/uxplay folder or uxplay in PATH).
Without it the test is skipped, or fails if CCNC_REQUIRE_UXPLAY=1.
"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pc"))

from PySide6.QtCore import QCoreApplication  # noqa: E402

from ccnc import airplay  # noqa: E402


def wait_for(app, cond, timeout):
    end = time.time() + timeout
    while time.time() < end and not cond():
        app.processEvents()
        time.sleep(0.05)
    app.processEvents()
    return cond()


def browse_mdns(name: str, timeout: float = 6.0) -> bool | None:
    """True/False: whether the receiver was found over mDNS; None: the zeroconf module is missing."""
    try:
        from zeroconf import ServiceBrowser, Zeroconf
    except ImportError:
        return None
    found = []

    class Listener:
        def add_service(self, _zc, _type, n):
            found.append(n)

        def update_service(self, *_):
            pass

        def remove_service(self, *_):
            pass

    zc = Zeroconf()
    try:
        ServiceBrowser(zc, "_airplay._tcp.local.", Listener())
        end = time.time() + timeout
        while time.time() < end and not any(name in n for n in found):
            time.sleep(0.2)
    finally:
        zc.close()
    print("mDNS:", found)
    return any(name in n for n in found)


def test_airplay_receiver():
    rx = airplay.AirPlayReceiver()
    if not rx.available:
        if os.environ.get("CCNC_REQUIRE_UXPLAY") == "1":
            raise AssertionError("uxplay not found")
        print("SKIP: uxplay not found")
        return
    print("uxplay:", rx.exe)
    print("command:", rx.command())
    app = QCoreApplication.instance() or QCoreApplication([])
    states = []
    rx.state_changed.connect(lambda s, d: states.append((s, d)))
    rx.start()
    try:
        ok = wait_for(app, lambda: rx.state in (airplay.READY, airplay.ERROR), 40)
        print("states:", states)
        print("log:", "\n".join(rx._log))
        assert ok and rx.state == airplay.READY, f"never became ready: {states}"
        mdns = browse_mdns(rx.name)
        assert mdns is not False, "receiver is not visible over mDNS"
        time.sleep(1)
        app.processEvents()
        assert rx.state == airplay.READY, states
    finally:
        rx.stop()
    assert rx.state == airplay.OFF and not rx.running


if __name__ == "__main__":
    test_airplay_receiver()
    print("OK")
