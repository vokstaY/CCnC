"""Подключение к телефону, декодирование H.264 и воспроизведение звука."""
import collections
import queue
import secrets
import socket
import ssl
import threading
import time

import av
import numpy as np
from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtGui import QImage

from . import protocol as P

try:
    import sounddevice as sd
except Exception:  # нет PortAudio — работаем без звука
    sd = None

AV_CODEC_FLAG_LOW_DELAY = 1 << 19
MAX_BACKLOG = 60       # кадров в очереди, после которых перескакиваем к свежему ключевому
MAX_FRAME_GAP = 0.1    # если декодер отстал, показываем хотя бы один кадр за это время, с
HANDSHAKE_TIMEOUT = 10  # the phone creates its certificate on the first connection, s
APPROVAL_TIMEOUT = 75  # телефон ждёт ответа 60 с, затем сам закрывает соединение


def pc_key() -> bytes:
    """Случайный ключ этого ПК; создаётся один раз и хранится в настройках."""
    settings = QSettings("CCnC", "CCnC")
    try:
        key = bytes.fromhex(settings.value("pc_key", ""))
    except (TypeError, ValueError):
        key = b""
    if len(key) != P.PEER_KEY_BYTES:
        key = secrets.token_bytes(P.PEER_KEY_BYTES)
        settings.setValue("pc_key", key.hex())
    return key


class AudioPlayer:
    """Небольшой джиттер-буфер поверх sounddevice с ограничением задержки."""

    def __init__(self, sample_rate: int = P.AUDIO_SAMPLE_RATE, channels: int = P.AUDIO_CHANNELS):
        self.sample_rate = sample_rate
        self.channels = channels
        bps = sample_rate * channels * 2
        self.START_BYTES = bps * 40 // 1000     # начинаем играть, накопив 40 мс
        self.MAX_BYTES = bps * 250 // 1000      # больше 250 мс — отстаём, срезаем
        self.TRIM_TO_BYTES = bps * 60 // 1000
        self._buf = bytearray()
        self._lock = threading.Lock()
        self._playing = False
        self._stream = None
        self.volume = 1.0
        self.muted = False
        self.error = None

    @property
    def available(self) -> bool:
        return sd is not None

    def start(self):
        if sd is None:
            self.error = "звук недоступен (нет PortAudio)"
            return
        try:
            self._stream = sd.RawOutputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="int16",
                blocksize=self.sample_rate // 100,
                latency="low",
                callback=self._callback,
            )
            self._stream.start()
        except Exception as e:  # нет устройства вывода и т.п.
            self.error = f"звук недоступен: {e}"
            self._stream = None

    def stop(self):
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        with self._lock:
            self._buf.clear()
            self._playing = False

    def feed(self, data: bytes):
        if self._stream is None:
            return
        with self._lock:
            self._buf += data
            if len(self._buf) > self.MAX_BYTES:
                cut = len(self._buf) - self.TRIM_TO_BYTES
                cut -= cut % (self.channels * 2)
                del self._buf[:cut]

    def _callback(self, outdata, frames, _time, _status):
        need = frames * self.channels * 2
        with self._lock:
            if not self._playing and len(self._buf) >= self.START_BYTES:
                self._playing = True
            if self._playing and len(self._buf) >= need:
                chunk = bytes(self._buf[:need])
                del self._buf[:need]
            else:
                if self._playing and len(self._buf) < need:
                    self._playing = False  # буфер опустел — снова копим
                chunk = None
        if chunk is None or self.muted or self.volume <= 0:
            outdata[:] = b"\x00" * need
            return
        if self.volume < 0.999:
            samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) * self.volume
            chunk = samples.astype(np.int16).tobytes()
        outdata[:] = chunk


class StreamClient(QObject):
    """Подключается к телефону и выдаёт кадры через сигнал frame_ready."""

    awaiting_approval = Signal()       # телефон спрашивает «Разрешить этому ПК?»
    connected = Signal(str, bool)      # имя телефона, есть ли звук
    frame_ready = Signal(QImage)
    stats = Signal(str)
    failed = Signal(str)
    disconnected = Signal()

    def __init__(self, host: str, port: int = P.STREAM_PORT, pc_name: str = None):
        super().__init__()
        self.host = host
        self.port = port
        self.pc_name = pc_name or socket.gethostname()
        self.audio = AudioPlayer()
        self._sock = None
        self._stop = threading.Event()
        self._video_q: "queue.Queue[tuple[int, bytes] | None]" = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._frames = 0
        self.end_reason = 0  # почему телефон закончил трансляцию (P.END_*), 0 — не сообщил

    # --- управление ---
    def start(self):
        t = threading.Thread(target=self._net_loop, name="ccnc-net", daemon=True)
        d = threading.Thread(target=self._decode_loop, name="ccnc-decode", daemon=True)
        self._threads = [t, d]
        t.start()
        d.start()

    def stop(self):
        self._stop.set()
        sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
        self._video_q.put(None)
        self.audio.stop()

    # --- сеть ---
    def _net_loop(self):
        try:
            sock = socket.create_connection((self.host, self.port), timeout=5)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
            self._sock = sock = P.tls_wrap(sock)
            sock.settimeout(HANDSHAKE_TIMEOUT)
            try:
                sock.do_handshake()
            except (ssl.SSLError, ConnectionError):  # versions before 1.0.0 do not speak TLS
                raise P.ProtocolError("На телефоне старая версия CCnC. Обновите приложение.")
            key = P.peer_key(pc_key(), sock.getpeercert(binary_form=True))
            sock.sendall(P.build_hello(self.pc_name, key))
            sock.settimeout(1)
            try:
                start = b""
                try:
                    start = P.recv_exact(sock, 1)
                except socket.timeout:
                    self.awaiting_approval.emit()
                sock.settimeout(APPROVAL_TIMEOUT)
                name, flags = P.read_hello(sock, start)
            except (socket.timeout, ConnectionError):
                raise ConnectionError("Телефон не принял подключение: в нём не нажали «Разрешить» "
                                      "или он уже показывает экран другому компьютеру.")
            sock.settimeout(None)
            has_audio = bool(flags & P.FLAG_AUDIO)
            if has_audio:
                self.audio.start()
            self.connected.emit(name, has_audio and self.audio.error is None)

            last_stats = time.monotonic()
            received = 0
            while not self._stop.is_set():
                ptype, _pts, payload = P.read_packet(sock)
                received += len(payload)
                if ptype == P.TYPE_AUDIO_PCM:
                    self.audio.feed(payload)
                elif ptype in (P.TYPE_VIDEO_CONFIG, P.TYPE_VIDEO_FRAME, P.TYPE_VIDEO_KEYFRAME):
                    self._video_q.put((ptype, payload))
                elif ptype == P.TYPE_END and payload:
                    self.end_reason = payload[0]
                now = time.monotonic()
                if now - last_stats >= 1.0:
                    dt = now - last_stats
                    fps = self._frames / dt
                    self._frames = 0
                    self.stats.emit(f"{fps:.0f} к/с · {received * 8 / dt / 1e6:.1f} Мбит/с")
                    received = 0
                    last_stats = now
        except Exception as e:
            if not self._stop.is_set():
                if isinstance(e, P.ProtocolError) or (isinstance(e, ConnectionError) and e.errno is None):
                    msg = str(e)  # наши собственные понятные сообщения
                else:
                    msg = ("Телефон не отвечает. Проверьте, что на нём нажата кнопка «Начать трансляцию» "
                           "и он в одной сети с компьютером.")
                self.failed.emit(msg)
        finally:
            self._video_q.put(None)
            if not self._stop.is_set():
                self.disconnected.emit()

    # --- декодирование ---
    def _decode_loop(self):
        ctx = av.CodecContext.create("h264", "r")
        try:
            ctx.flags |= AV_CODEC_FLAG_LOW_DELAY
        except Exception:
            pass
        try:
            ctx.thread_type = "SLICE"  # без задержки на кадр, как при FRAME-потоках
        except Exception:
            pass
        config = b""
        started = False
        waiting = None    # последний декодированный, но ещё не показанный кадр
        last_shown = 0.0
        backlog = collections.deque()  # взятое из очереди, но ещё не декодированное
        while not self._stop.is_set():
            if not backlog:
                backlog.append(self._video_q.get())
            if self._video_q.qsize() > MAX_BACKLOG:
                self._skip_to_keyframe(backlog)
            item = backlog.popleft()
            if item is None:
                break
            ptype, data = item
            if ptype == P.TYPE_VIDEO_CONFIG:
                config = data
            elif started or ptype == P.TYPE_VIDEO_KEYFRAME:
                started = True
                if ptype == P.TYPE_VIDEO_KEYFRAME:
                    data = config + data
                # Кадры нельзя выбрасывать в ожидании ключевого: с неподвижного экрана телефон
                # новых не шлёт, и картинка зависла бы. Поэтому декодируем всё, и после ошибки тоже.
                try:
                    for frame in ctx.decode(av.Packet(data)):
                        waiting = frame
                except av.error.FFmpegError:
                    pass
            # Отстали — пропускаем только показ: он дороже декодирования. Последний кадр покажем всегда.
            more = backlog or not self._video_q.empty()
            behind = more and time.monotonic() - last_shown < MAX_FRAME_GAP
            if waiting is None or behind:
                continue
            img = self._to_qimage(waiting)
            waiting = None
            last_shown = time.monotonic()
            if img is not None:
                self._frames += 1
                self.frame_ready.emit(img)

    def _skip_to_keyframe(self, backlog: collections.deque):
        """Не успеваем даже декодировать: перейти к последнему ключевому кадру, если он уже пришёл."""
        while True:
            try:
                backlog.append(self._video_q.get_nowait())
            except queue.Empty:
                break
        items = list(backlog)
        keys = [i for i, it in enumerate(items) if it and it[0] == P.TYPE_VIDEO_KEYFRAME]
        if keys:
            configs = [it for it in items[:keys[-1]] if it and it[0] == P.TYPE_VIDEO_CONFIG]
            backlog.clear()
            backlog.extend(configs[-1:] + items[keys[-1]:])

    @staticmethod
    def _to_qimage(frame) -> QImage | None:
        try:
            rgb = np.ascontiguousarray(frame.to_ndarray(format="rgb24"))
        except Exception:
            return None
        h, w, _ = rgb.shape
        img = QImage(rgb.data, w, h, rgb.strides[0], QImage.Format.Format_RGB888)
        return img.copy()  # отвязываем от буфера numpy
