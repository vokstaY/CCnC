"""Приём Miracast: встроенная в Android трансляция экрана (Screencast, Smart View,
«Беспроводной дисплей» и т. п.), приложение на телефоне не нужно.

Связь с телефоном (Wi-Fi Direct), расшифровку и декодирование делает сама Windows:
Windows.Media.Miracast.MiracastReceiver + MediaPlayer. Мы забираем готовые кадры
(режим frame server) и показываем их в окне CCnC, звук играет MediaPlayer.
Нужны Windows 10 1903+ и Wi-Fi адаптер с поддержкой Miracast.
"""
import platform
import queue
import sys
import threading
import time
from collections import deque

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from .airplay import CONNECTED, ERROR, OFF, READY, STARTING, receiver_name

IS_WINDOWS = sys.platform == "win32"
import_error: str | None = None

if IS_WINDOWS:
    try:
        # часть модулей winrt подгружает из C++ по имени, поэтому импортируем их явно
        import winrt.windows.applicationmodel.core  # noqa: F401
        import winrt.windows.foundation  # noqa: F401
        import winrt.windows.foundation.collections  # noqa: F401
        import winrt.windows.graphics.directx.direct3d11  # noqa: F401
        import winrt.windows.graphics.directx.direct3d11.interop  # noqa: F401
        import winrt.windows.media.core  # noqa: F401
        import winrt.windows.media.miracast as wm
        import winrt.windows.media.playback as wp
        from winrt.runtime import ApartmentType, init_apartment, uninit_apartment

        from .d3d import FrameGrabber
    except Exception as e:
        import_error = f"{type(e).__name__}: {e}"
else:
    import_error = "Miracast работает только в Windows"

_START_ERRORS = {
    "MIRACAST_NOT_SUPPORTED": "Wi-Fi адаптер этого ПК не поддерживает приём Miracast.",
    "ACCESS_DENIED": "Windows запретила приём Miracast (возможно, он отключён политикой).",
}


class PlayerAudio:
    """Громкость MediaPlayer с тем же интерфейсом, что у stream.AudioPlayer."""

    error = None

    def __init__(self):
        self._player = None
        self._volume = 1.0
        self._muted = False

    def attach(self, player):
        self._player = player
        self._apply()

    def _apply(self):
        player = self._player
        if player is not None:
            try:
                player.volume = max(0.0, min(1.0, self._volume))
                player.is_muted = self._muted
            except OSError:
                pass  # проигрыватель уже закрыт

    @property
    def volume(self) -> float:
        return self._volume

    @volume.setter
    def volume(self, value: float):
        self._volume = value
        self._apply()

    @property
    def muted(self) -> bool:
        return self._muted

    @muted.setter
    def muted(self, value: bool):
        self._muted = value
        self._apply()


class PlayerStream(QObject):
    """Проигрывает MediaSource и выдаёт кадры сигналом frame_ready, как AirPlayStream."""

    frame_ready = Signal(QImage)
    stats = Signal(str)

    def __init__(self, log=print):
        super().__init__()
        self.audio = PlayerAudio()
        self.last_frame_time = 0.0
        self._log = log
        self._player = None
        self._tokens = None
        self._grabber = None
        self._lock = threading.Lock()  # кадр и закрытие не должны пересекаться
        self._frames = 0
        self._stats_time = 0.0
        self._failed_once = False

    def open(self, source):
        self.close()
        self._grabber = FrameGrabber()
        self._failed_once = False
        self._frames, self._stats_time = 0, time.monotonic()
        player = wp.MediaPlayer()
        player.real_time_playback = True
        player.is_video_frame_server_enabled = True
        self._tokens = (player.add_video_frame_available(self._on_frame),
                        player.add_media_failed(self._on_failed))
        self._player = player
        self.audio.attach(player)
        player.source = source
        player.play()

    def close(self):
        with self._lock:
            player, self._player = self._player, None
            grabber, self._grabber = self._grabber, None
            self.audio.attach(None)
        if player is not None:
            try:
                player.remove_video_frame_available(self._tokens[0])
                player.remove_media_failed(self._tokens[1])
                player.close()
            except OSError as e:
                self._log(f"закрытие проигрывателя: {e}")
        if grabber is not None:
            grabber.close()

    def _on_frame(self, player, _args):
        try:
            with self._lock:
                if self._player is None:
                    return
                session = player.playback_session
                w, h = session.natural_video_width, session.natural_video_height
                if not w or not h:
                    return
                self._grabber.ensure_size(w, h)
                player.copy_frame_to_video_surface(self._grabber.surface)
                img = self._grabber.read()
            now = time.monotonic()
            self.last_frame_time = now
            self._frames += 1
            self.frame_ready.emit(img)
            if now - self._stats_time >= 1.0:
                self.stats.emit(f"{self._frames / (now - self._stats_time):.0f} к/с")
                self._frames, self._stats_time = 0, now
        except Exception as e:
            if not self._failed_once:  # не засорять журнал одной и той же ошибкой 60 раз в секунду
                self._failed_once = True
                self._log(f"ошибка кадра: {type(e).__name__}: {e}")

    def _on_failed(self, _player, args):
        try:
            self._log(f"проигрыватель: ошибка {args.error} {args.error_message}")
        except Exception as e:
            self._log(f"проигрыватель: ошибка ({e})")


class MiracastReceiver(QObject):
    """Включает приём Miracast. Интерфейс как у AirPlayReceiver.

    Вся работа с WinRT идёт в отдельном потоке: главный поток Qt для неё не подходит
    (STA), а запуск приёмника занимает до нескольких секунд.
    """

    state_changed = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.name = receiver_name()
        self.state = OFF
        self.stream: PlayerStream | None = None
        self._log_lines: deque[str] = deque(maxlen=200)
        self._queue: queue.Queue | None = None
        self._thread: threading.Thread | None = None

    @property
    def available(self) -> bool:
        return import_error is None

    @property
    def running(self) -> bool:
        return self._queue is not None

    # ---------- вызывается из окна ----------
    def start(self):
        if self.running:
            return
        if not self.available:
            self._set(ERROR, "Модуль Miracast недоступен.")
            return
        previous = self._thread
        self._queue = queue.Queue()
        self.stream = PlayerStream(self._log)
        self._set(STARTING, "")
        self._thread = threading.Thread(
            target=self._run, args=(self._queue, self.stream, previous), name="miracast", daemon=True)
        self._thread.start()

    def stop(self, wait: float = 0):
        q, self._queue = self._queue, None
        if q is not None:
            self.stream = None
            q.put(("stop", None))
            self._set(OFF, "")
        if wait and self._thread is not None:
            self._thread.join(wait)

    def restart(self):
        """Отключает телефон; приёмник продолжает ждать новых подключений."""
        if self._queue is not None:
            self._queue.put(("disconnect", None))

    def diagnostics(self) -> str:
        from . import __version__
        return "\n".join([
            f"CCnC {__version__} · {platform.platform()}",
            f"Miracast: имя {self.name}, состояние {self.state}, модуль: {import_error or 'есть'}",
            "", "Журнал Miracast:", *list(self._log_lines)])

    # ---------- поток приёмника ----------
    def _run(self, q: queue.Queue, stream: PlayerStream, previous: threading.Thread | None):
        if previous is not None:
            previous.join()  # прошлый сеанс должен освободить приёмник
        init_apartment(ApartmentType.MULTI_THREADED)
        session = receiver = saved = None
        connection = None
        try:
            receiver = wm.MiracastReceiver()
            status = receiver.get_status()
            self._log(f"Wi-Fi: {status.wi_fi_status.name}, приёмник: {status.listening_status.name}")
            saved = receiver.get_current_settings()
            session = self._start_session(receiver, q)
            if q is self._queue:
                self._set(READY, "")
            while True:
                event, arg = q.get()
                if event == "stop":
                    break
                if event == "connected":
                    connection = arg
                    name = arg.transmitter.name or "Android"
                    self._log(f"подключается: {name}")
                    if q is self._queue:
                        self._set(CONNECTED, name)
                elif event == "media":
                    self._log("телефон начал передачу")
                    source, deferral = arg
                    try:
                        stream.open(source)
                    finally:
                        deferral.complete()
                elif event in ("disconnect", "disconnected"):
                    self._log("отключаем телефон" if event == "disconnect" else "телефон отключился")
                    stream.close()
                    if event == "disconnect" and connection is not None:
                        self._disconnect(connection)
                    connection = None
                    if q is self._queue:
                        self._set(READY, "")
        except Exception as e:
            self._log(f"ошибка: {type(e).__name__}: {e}")
            if q is self._queue:
                self._queue = None
                self.stream = None
                self._set(ERROR, str(e) if isinstance(e, StartError) else f"Ошибка Miracast: {e}")
        finally:
            self._cleanup(stream, connection, session, receiver, saved)
            connection = session = receiver = saved = None
            uninit_apartment()

    def _start_session(self, receiver, q: queue.Queue):
        settings = receiver.get_default_settings()
        settings.friendly_name = self.name
        settings.model_name = "CCnC"
        settings.model_number = "1"
        # без PIN: приём включается вручную и только на время работы CCnC
        settings.authorization_method = wm.MiracastReceiverAuthorizationMethod.NONE
        settings.require_authorization_from_known_transmitters = False
        applied = receiver.disconnect_all_and_apply_settings(settings)
        self._log(f"настройки: {applied.status.name}")

        session = receiver.create_session(None)
        session.allow_connection_takeover = False
        session.max_simultaneous_connections = 1
        # без обработчиков событий Windows не запускает приёмник (E_INVALIDARG)
        session.add_connection_created(lambda _s, a: self._post(q, "connected", lambda: a.connection))
        session.add_media_source_created(lambda _s, a: self._post(q, "media", lambda: (a.media_source, a.get_deferral())))
        session.add_disconnected(lambda _s, a: self._post(q, "disconnected", lambda: None))
        result = session.start()
        self._log(f"запуск: {result.status.name}, код 0x{result.extended_error.value & 0xFFFFFFFF:08X}")
        if result.status != wm.MiracastReceiverSessionStartStatus.SUCCESS:
            session.close()
            raise StartError(_START_ERRORS.get(
                result.status.name,
                "Windows не смогла включить приём Miracast. Проверьте, что Wi-Fi на ПК включён."))
        return session

    def _post(self, q: queue.Queue, event: str, get):
        try:
            q.put((event, get()))
        except Exception as e:
            self._log(f"событие {event}: {type(e).__name__}: {e}")

    def _disconnect(self, connection):
        try:
            connection.disconnect(wm.MiracastReceiverDisconnectReason.DISCONNECTED_BY_USER)
        except Exception as e:
            self._log(f"отключение: {e}")

    def _cleanup(self, stream, connection, session, receiver, saved):
        steps = [stream.close]
        if connection is not None:
            steps.append(lambda: self._disconnect(connection))
        if session is not None:
            steps.append(session.close)
        if saved is not None:  # имя и PIN-режим общие для Windows, возвращаем как было
            steps.append(lambda: receiver.disconnect_all_and_apply_settings(saved))
        for step in steps:
            try:
                step()
            except Exception as e:
                self._log(f"остановка: {type(e).__name__}: {e}")

    def _set(self, state: str, detail: str):
        self.state = state
        self.state_changed.emit(state, detail)

    def _log(self, line: str):
        self._log_lines.append(f"{time.strftime('%H:%M:%S')} {line}")


class StartError(RuntimeError):
    """Приёмник не запустился; текст можно показать пользователю."""
