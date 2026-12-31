"""Receives AirPlay (Screen Mirroring) from an iPhone/iPad through the bundled UxPlay.

UxPlay (https://github.com/FDH2/UxPlay, GPL-3.0) runs as a separate process:
it announces the PC on the network over mDNS, receives and decrypts the iPhone stream and
forwards the picture and sound over RTP to localhost, where the CCnC window shows them
(see airplay_stream.py). This file starts and stops UxPlay and tracks its state.
"""
import ipaddress
import os
import platform
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .airplay_stream import AirPlayStream

IS_WINDOWS = sys.platform == "win32"
EXE_NAME = "uxplay.exe" if IS_WINDOWS else "uxplay"

# Receiver states
OFF, STARTING, READY, CONNECTED, ERROR = "off", "starting", "ready", "connected", "error"

# The report and error details are in English for everyone: they are read by the developers.
CPU_UNSUPPORTED = "CPU does not support"

_RE_READY = re.compile(r"Initialized server socket")
_RE_CLIENT = re.compile(r"connection request from (.+?) \((.*?)\)")
_RE_CLOSED = re.compile(r"Connection closed on socket")
_RE_IP = re.compile(r"mDNS: using IPv4 address ([0-9.]+)")


def app_dir() -> Path:
    """The folder with CCnC.exe (or pc/ when running from source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def find_uxplay() -> Path | None:
    """Looks for uxplay: the CCNC_UXPLAY variable → the uxplay folder next to the program → PATH."""
    env = os.environ.get("CCNC_UXPLAY")
    if env and Path(env).is_file():
        return Path(env)
    bundled = app_dir() / "uxplay" / "bin" / EXE_NAME
    if bundled.is_file():
        return bundled
    found = shutil.which("uxplay")
    return Path(found) if found else None


def receiver_name() -> str:
    """The name under which the PC appears in Screen Mirroring on the iPhone."""
    host = socket.gethostname().split(".")[0] or "PC"
    return f"CCnC ({host})"


_BAD_IFACE = ("vpn", "radmin", "hamachi", "zerotier", "tailscale", "wireguard", "wintun", "openvpn",
              "tap", "tun", "vgate", "vethernet", "hyper-v", "virtualbox", "vmware", "vmnet", "wsl",
              "docker", "loopback", "npcap", "bluetooth",
              "*")  # Wi-Fi Direct: "Local Area Connection* 1" in every Windows language
_GOOD_IFACE = ("wi-fi", "wifi", "wlan", "wireless", "беспровод", "inalámbric", "ethernet", "eth", "en")


def _iface_score(name: str, ip: str) -> int:
    low = name.lower()
    score = 0
    if any(b in low for b in _BAD_IFACE):
        score -= 100
    if ipaddress.ip_address(ip).is_private:
        score += 10
    if any(low.startswith(g) or g in low for g in _GOOD_IFACE[:-3]) or low.startswith(_GOOD_IFACE[-3:]):
        score += 5
    return score


def lan_interfaces() -> list[tuple[str, str]]:
    """Networks where the receiver can be announced: [(ip, adapter name)], best first."""
    try:
        import psutil
        addrs, stats = psutil.net_if_addrs(), psutil.net_if_stats()
    except Exception:
        return []
    out = []
    for name, items in addrs.items():
        st = stats.get(name)
        if st is not None and not st.isup:
            continue
        for a in items:
            if a.family != socket.AF_INET:
                continue
            ip = ipaddress.ip_address(a.address)
            if ip.is_loopback or ip.is_link_local:
                continue
            out.append((a.address, name))
    out.sort(key=lambda t: -_iface_score(t[1], t[0]))
    return out


def _bundle_env(exe: Path) -> dict:
    """Environment variables for the bundled UxPlay (its own GStreamer sits next to it)."""
    env = os.environ.copy()
    root = exe.parent.parent
    plugins = root / "lib" / "gstreamer-1.0"
    if not plugins.is_dir():
        return env  # system uxplay: let it use the system GStreamer
    env["PATH"] = str(exe.parent) + os.pathsep + env.get("PATH", "")
    env["GST_PLUGIN_SYSTEM_PATH_1_0"] = str(plugins)
    env["GST_PLUGIN_PATH_1_0"] = ""
    scanner = root / "libexec" / "gstreamer-1.0" / ("gst-plugin-scanner" + (".exe" if IS_WINDOWS else ""))
    if scanner.is_file():
        env["GST_PLUGIN_SCANNER_1_0"] = str(scanner)
    cache = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "CCnC"
    try:
        cache.mkdir(parents=True, exist_ok=True)
        env["GST_REGISTRY_1_0"] = str(cache / "gst-registry.bin")
    except OSError:
        pass
    return env


def _kill_stale(exe: Path):
    """Closes a uxplay left over from a previous run of CCnC (for example, after a crash)."""
    try:
        import psutil
    except ImportError:
        return
    target = str(exe.resolve()).lower()
    for p in psutil.process_iter(["exe"]):
        try:
            if (p.info["exe"] or "").lower() == target:
                p.kill()
        except (psutil.Error, OSError):
            pass


class AirPlayReceiver(QObject):
    """Runs UxPlay and reports its state through the state_changed(state, details) signal."""

    state_changed = Signal(str, str)

    def __init__(self, exe: Path | None = None):
        super().__init__()
        self.exe = exe if exe is not None else find_uxplay()
        self.name = receiver_name()
        self.state = OFF
        self.ip = ""          # IP to announce the receiver on ("" lets UxPlay decide)
        self.announced_ip = ""
        self._proc: subprocess.Popen | None = None
        self.stream: AirPlayStream | None = None
        self._log: deque[str] = deque(maxlen=400)
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return self.exe is not None

    @property
    def running(self) -> bool:
        return self._proc is not None

    def command(self) -> list[str]:
        cmd = [str(self.exe), "-n", self.name, "-nh", "-nohold"]
        if self.stream is not None:
            cmd += self.stream.uxplay_args()
        # extra uxplay options for advanced users (for example, "-vs d3d12videosink -fs")
        cmd += shlex.split(os.environ.get("CCNC_UXPLAY_ARGS", ""), posix=not IS_WINDOWS)
        if not IS_WINDOWS and shutil.which("stdbuf"):
            # a system uxplay buffers its output into the pipe: ask for line buffering
            cmd = ["stdbuf", "-oL", "-eL"] + cmd
        return cmd

    def start(self):
        if self._proc is not None:
            return
        if not self.available:
            self._set(ERROR, "The AirPlay module (uxplay) was not found.")
            return
        _kill_stale(self.exe)
        self._log.clear()
        self.announced_ip = ""
        env = _bundle_env(self.exe)
        if self.ip:
            env["UXPLAY_MDNS_IPV4"] = self.ip
        try:
            self.stream = AirPlayStream()
        except OSError as e:
            self._set(ERROR, f"Could not open video ports: {e}")
            return
        kwargs = {}
        if IS_WINDOWS:
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            proc = subprocess.Popen(
                self.command(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=str(self.exe.parent),
                env=env,
                **kwargs,
            )
        except OSError as e:
            self.stream.stop()
            self.stream = None
            self._set(ERROR, f"Could not start AirPlay: {e}")
            return
        self.stream.start()
        self._proc = proc
        self._set(STARTING, "")
        threading.Thread(target=self._read, args=(proc,), daemon=True).start()

    def stop(self):
        with self._lock:
            proc, self._proc = self._proc, None
            stream, self.stream = self.stream, None
        if stream is not None:
            stream.stop()
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
            except OSError:
                pass
        self._set(OFF, "")

    def restart(self):
        """Disconnects the iPhone: UxPlay restarts and waits for a connection again."""
        self.stop()
        self.start()

    def _read(self, proc: subprocess.Popen):
        assert proc.stdout is not None
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            self._log.append(line)
            if proc is not self._proc:
                continue
            if m := _RE_IP.search(line):
                self.announced_ip = m.group(1)
            if _RE_READY.search(line):
                self._set(READY, "")
            elif m := _RE_CLIENT.search(line):
                self._set(CONNECTED, m.group(1))
            elif _RE_CLOSED.search(line) and self.state == CONNECTED:
                self._set(READY, "")
        code = proc.wait()
        with self._lock:
            unexpected = proc is self._proc
            stream = None
            if unexpected:
                self._proc = None
                stream, self.stream = self.stream, None
        if stream is not None:
            stream.stop()
        if unexpected:
            tail = "\n".join(list(self._log)[-6:])
            hint = ""
            if code in (3221225501, -1073741795):  # 0xC000001D: illegal instruction
                hint = f"\n{CPU_UNSUPPORTED} the instructions the AirPlay module was built for."
            self._set(ERROR, f"AirPlay stopped (code {code}).{hint}\n{tail}".strip())

    def _set(self, state: str, detail: str):
        self.state = state
        self.state_changed.emit(state, detail)

    def diagnostics(self) -> str:
        """Text for the "copy report" button: everything needed to see why the iPhone cannot find the PC."""
        from . import __version__
        lines = [
            f"CCnC {__version__} · {platform.platform()}",
            f"Receiver name: {self.name}",
            f"uxplay: {self.exe or 'not found'}",
            f"State: {self.state} · chosen network: {self.ip or 'auto'} · announced IP: {self.announced_ip or '?'}",
            "",
            "Networks (best first):",
        ]
        lines += [f"  {ip:15}  {name}  (score {_iface_score(name, ip)})" for ip, name in lan_interfaces()]
        proc = self._proc
        if proc is not None:
            try:
                import psutil
                conns = psutil.Process(proc.pid).net_connections(kind="inet")
                ports = sorted({f"{c.type.name[5:]} {c.laddr.port}" for c in conns if c.laddr})
                lines += ["", "uxplay ports: " + (", ".join(ports) or "none")]
            except Exception as e:
                lines += ["", f"uxplay ports: unknown ({e})"]
        if IS_WINDOWS:
            lines += ["", _windows_network_report(self.exe)]
        lines += ["", "uxplay log:"] + list(self._log)
        return "\n".join(lines)


def _windows_network_report(exe: Path | None) -> str:
    """Windows network profiles and firewall rules for uxplay.exe (read only)."""
    ps = (
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8;"
        "Get-NetConnectionProfile | ForEach-Object { 'Profile: ' + $_.InterfaceAlias + ' = ' + $_.NetworkCategory };"
        "Get-NetFirewallApplicationFilter | Where-Object Program -like '*uxplay*' | ForEach-Object {"
        " $r = $_ | Get-NetFirewallRule;"
        " 'Firewall: ' + $r.DisplayName + ' | ' + $r.Direction + ' ' + $r.Action + ' | enabled=' + $r.Enabled"
        " + ' | profiles=' + $r.Profile + ' | ' + $_.Program }"
    )
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        text = out.stdout.decode("utf-8", "replace").strip()
        if "Firewall" not in text:
            text += "\nFirewall: no rules for uxplay.exe"
        return text
    except Exception as e:
        return f"Network/firewall: unknown ({e})"
