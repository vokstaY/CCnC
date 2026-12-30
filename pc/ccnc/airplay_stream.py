"""Приём картинки и звука от UxPlay по RTP на localhost и показ в окне CCnC.

UxPlay расшифровывает поток iPhone и пересылает:
  * видео — H.264 в RTP (rtph264pay, RFC 6184) на 127.0.0.1:video_port;
  * звук — PCM 16 бит big-endian 44.1 кГц стерео в RTP (rtpL16pay) на 127.0.0.1:audio_port.
Здесь пакеты собираются обратно, видео декодируется PyAV, звук играет AudioPlayer.
Синхронизации звука и видео нет (как и у Android-трансляции): всё показывается сразу.
"""
import queue
import socket
import struct
import threading
import time

import av
import numpy as np
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from .i18n import tr
from .stream import AV_CODEC_FLAG_LOW_DELAY, AudioPlayer, StreamClient

AUDIO_RATE = 44100
START_CODE = b"\x00\x00\x00\x01"
NAL_IDR, NAL_SPS, NAL_PPS, NAL_STAP_A, NAL_FU_A = 5, 7, 8, 24, 28


def rtp_payload(packet: bytes) -> tuple[int, bool, bytes] | None:
    """Разбирает RTP-заголовок: (номер, маркер, полезная нагрузка) или None."""
    if len(packet) < 12 or packet[0] >> 6 != 2:
        return None
    first, second, seq = struct.unpack_from("!BBH", packet)
    offset = 12 + 4 * (first & 0x0F)
    if first & 0x10:  # расширение заголовка
        if len(packet) < offset + 4:
            return None
        offset += 4 + 4 * struct.unpack_from("!H", packet, offset + 2)[0]
    end = len(packet)
    if first & 0x20:  # выравнивание в конце
        end -= packet[-1]
    if offset > end:
        return None
    return seq, bool(second & 0x80), packet[offset:end]


class H264Depacketizer:
    """Собирает NAL-блоки из RTP (single NAL, STAP-A, FU-A) в кадры Annex-B."""

    def __init__(self):
        self._au: list[bytes] = []
        self._fu: bytearray | None = None
        self._last_seq: int | None = None
        self.broken = False  # был потерян пакет в текущем кадре

    def push(self, packet: bytes) -> bytes | None:
        """Добавляет RTP-пакет; возвращает готовый кадр (access unit), когда пришёл маркер."""
        parsed = rtp_payload(packet)
        if parsed is None:
            return None
        seq, marker, data = parsed
        if self._last_seq is not None and seq != (self._last_seq + 1) & 0xFFFF:
            self.broken = True
            self._fu = None
        self._last_seq = seq
        if data:
            nal_type = data[0] & 0x1F
            if nal_type == NAL_FU_A and len(data) >= 2:
                start, end = data[1] & 0x80, data[1] & 0x40
                if start:
                    self._fu = bytearray([(data[0] & 0xE0) | (data[1] & 0x1F)])
                if self._fu is not None:
                    self._fu += data[2:]
                    if end:
                        self._au.append(bytes(self._fu))
                        self._fu = None
            elif nal_type == NAL_STAP_A:
                pos = 1
                while pos + 2 <= len(data):
                    size = struct.unpack_from("!H", data, pos)[0]
                    pos += 2
                    self._au.append(data[pos:pos + size])
                    pos += size
            elif 1 <= nal_type <= 23:
                self._au.append(data)
        if not marker:
            return None
        au, self._au = self._au, []
        self._fu = None
        if not au:
            return None
        return b"".join(START_CODE + n for n in au)


def nal_types(au: bytes) -> set[int]:
    return {au[i + 4] & 0x1F for i in range(len(au) - 4) if au[i:i + 4] == START_CODE}


class AirPlayStream(QObject):
    """Слушает RTP от UxPlay, выдаёт кадры (frame_ready) и играет звук."""

    frame_ready = Signal(QImage)
    stats = Signal(str)

    def __init__(self):
        super().__init__()
        self.audio = AudioPlayer(sample_rate=AUDIO_RATE, channels=2)
        self._video_sock = self._bind()
        self._audio_sock = self._bind()
        self.video_port = self._video_sock.getsockname()[1]
        self.audio_port = self._audio_sock.getsockname()[1]
        self._stop = threading.Event()
        self._q: "queue.Queue[bytes | None]" = queue.Queue()
        self._frames = 0
        self._bytes = 0
        self.last_frame_time = 0.0
        self._threads: list[threading.Thread] = []

    @staticmethod
    def _bind() -> socket.socket:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
        except OSError:
            pass
        s.bind(("127.0.0.1", 0))
        s.settimeout(0.5)
        return s

    def uxplay_args(self) -> list[str]:
        """Ключи UxPlay: слать видео и звук сюда, без своего окна и без задержки на синхронизацию."""
        return [
            "-vrtp", f"config-interval=-1 mtu=16000 ! udpsink host=127.0.0.1 port={self.video_port} sync=false",
            "-artp", f"pt=96 ! udpsink host=127.0.0.1 port={self.audio_port} sync=false",
            "-vsync", "no",
            # UxPlay по умолчанию просит у iPhone не больше 30 к/с; разрешаем 60
            "-fps", "60",
        ]

    def start(self):
        self.audio.start()
        for target, name in ((self._video_loop, "ap-video"), (self._audio_loop, "ap-audio"),
                             (self._decode_loop, "ap-decode")):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self):
        self._stop.set()
        self._q.put(None)
        self.audio.stop()
        for s in (self._video_sock, self._audio_sock):
            try:
                s.close()
            except OSError:
                pass
        # дождаться потоков, чтобы они не слали сигналы уже удалённому объекту
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(timeout=2)

    # --- приём ---
    def _video_loop(self):
        depay = H264Depacketizer()
        last_stats = time.monotonic()
        while not self._stop.is_set():
            try:
                packet = self._video_sock.recv(65536)
            except socket.timeout:
                packet = None
            except OSError:
                break
            if packet:
                self._bytes += len(packet)
                au = depay.push(packet)
                if au is not None:
                    # iPhone шлёт ключевые кадры редко, поэтому после потери пакета не ждём
                    # следующий, а декодируем дальше: FFmpeg сам замажет испорченный участок.
                    depay.broken = False
                    self._q.put(au)
            now = time.monotonic()
            if self._stop.is_set():
                break
            if now - last_stats >= 1.0 and self.last_frame_time and now - self.last_frame_time < 2:
                dt = now - last_stats
                self.stats.emit(tr("stats", fps=self._frames / dt, mbps=self._bytes * 8 / dt / 1e6))
                self._frames = self._bytes = 0
                last_stats = now
            elif now - last_stats >= 1.0:
                self._frames = self._bytes = 0
                last_stats = now

    def _audio_loop(self):
        while not self._stop.is_set():
            try:
                packet = self._audio_sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            parsed = rtp_payload(packet)
            if parsed is None or not parsed[2]:
                continue
            pcm = np.frombuffer(parsed[2], dtype=">i2").astype("<i2").tobytes()
            self.audio.feed(pcm)

    # --- декодирование ---
    def _decode_loop(self):
        ctx = av.CodecContext.create("h264", "r")
        try:
            ctx.flags |= AV_CODEC_FLAG_LOW_DELAY
            ctx.thread_type = "SLICE"
        except Exception:
            pass
        need_key = True
        while not self._stop.is_set():
            au = self._q.get()
            if au is None:
                break
            if need_key:  # начинаем с кадра, где есть SPS (параметры потока)
                if NAL_SPS not in nal_types(au):
                    continue
                need_key = False
            try:
                frames = ctx.decode(av.Packet(au))
            except av.error.FFmpegError:
                continue
            for frame in frames:
                img = StreamClient._to_qimage(frame)
                if img is not None and not self._stop.is_set():
                    self._frames += 1
                    self.last_frame_time = time.monotonic()
                    self.frame_ready.emit(img)
