"""Приём AirPlay («Повтор экрана») с iPhone/iPad через встроенный UxPlay.

UxPlay (https://github.com/FDH2/UxPlay, GPL-3.0) запускается отдельным процессом:
он объявляет ПК в сети через mDNS, принимает картинку и звук и показывает их
в собственном окне. CCnC только запускает/останавливает его и показывает статус.
"""
import os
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

IS_WINDOWS = sys.platform == "win32"
EXE_NAME = "uxplay.exe" if IS_WINDOWS else "uxplay"

# Состояния приёмника
OFF, STARTING, READY, CONNECTED, ERROR = "off", "starting", "ready", "connected", "error"

_RE_READY = re.compile(r"Initialized server socket")
_RE_CLIENT = re.compile(r"connection request from (.+?) \((.*?)\)")
_RE_CLOSED = re.compile(r"Connection closed on socket")


def app_dir() -> Path:
    """Папка, где лежит CCnC.exe (или pc/ при запуске из исходников)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def find_uxplay() -> Path | None:
    """Ищет uxplay: переменная CCNC_UXPLAY → папка uxplay рядом с программой → PATH."""
    env = os.environ.get("CCNC_UXPLAY")
    if env and Path(env).is_file():
        return Path(env)
    bundled = app_dir() / "uxplay" / "bin" / EXE_NAME
    if bundled.is_file():
        return bundled
    found = shutil.which("uxplay")
    return Path(found) if found else None


def receiver_name() -> str:
    """Имя, под которым ПК виден в «Повторе экрана» на iPhone."""
    host = socket.gethostname().split(".")[0] or "PC"
    return f"CCnC ({host})"


def _bundle_env(exe: Path) -> dict:
    """Переменные окружения для UxPlay из нашей поставки (свой GStreamer рядом с ним)."""
    env = os.environ.copy()
    root = exe.parent.parent
    plugins = root / "lib" / "gstreamer-1.0"
    if not plugins.is_dir():
        return env  # системный uxplay — пусть берёт системный GStreamer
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
    """Закрывает uxplay, оставшийся от прошлого запуска CCnC (например, после сбоя)."""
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
    """Запускает UxPlay и сообщает о его состоянии сигналом state_changed(состояние, подробности)."""

    state_changed = Signal(str, str)

    def __init__(self, exe: Path | None = None):
        super().__init__()
        self.exe = exe if exe is not None else find_uxplay()
        self.name = receiver_name()
        self.state = OFF
        self._proc: subprocess.Popen | None = None
        self._log: deque[str] = deque(maxlen=12)
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return self.exe is not None

    @property
    def running(self) -> bool:
        return self._proc is not None

    def command(self) -> list[str]:
        cmd = [str(self.exe), "-n", self.name, "-nh", "-nohold"]
        if IS_WINDOWS:
            # d3d11: работает и на старых видеокартах; Alt+Enter — полный экран.
            cmd += ["-vs", "d3d11videosink", "-as", "wasapisink"]
        # дополнительные ключи uxplay для опытных (например, "-vs d3d12videosink -fs")
        cmd += shlex.split(os.environ.get("CCNC_UXPLAY_ARGS", ""), posix=not IS_WINDOWS)
        if not IS_WINDOWS and shutil.which("stdbuf"):
            # системный uxplay буферизует вывод в канал — просим построчный
            cmd = ["stdbuf", "-oL", "-eL"] + cmd
        return cmd

    def start(self):
        if self._proc is not None:
            return
        if not self.available:
            self._set(ERROR, "Модуль AirPlay (uxplay) не найден.")
            return
        _kill_stale(self.exe)
        self._log.clear()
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
                env=_bundle_env(self.exe),
                **kwargs,
            )
        except OSError as e:
            self._set(ERROR, f"Не удалось запустить AirPlay: {e}")
            return
        self._proc = proc
        self._set(STARTING, "")
        threading.Thread(target=self._read, args=(proc,), daemon=True).start()

    def stop(self):
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
            except OSError:
                pass
        self._set(OFF, "")

    def _read(self, proc: subprocess.Popen):
        assert proc.stdout is not None
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            self._log.append(line)
            if proc is not self._proc:
                continue
            if _RE_READY.search(line):
                self._set(READY, "")
            elif m := _RE_CLIENT.search(line):
                self._set(CONNECTED, m.group(1))
            elif _RE_CLOSED.search(line) and self.state == CONNECTED:
                self._set(READY, "")
        code = proc.wait()
        with self._lock:
            unexpected = proc is self._proc
            if unexpected:
                self._proc = None
        if unexpected:
            tail = "\n".join(list(self._log)[-6:])
            self._set(ERROR, f"AirPlay остановился (код {code}).\n{tail}".strip())

    def _set(self, state: str, detail: str):
        self.state = state
        self.state_changed.emit(state, detail)
