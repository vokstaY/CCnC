"""Connects to the phone, decodes H.264 and plays sound."""
import collections
import itertools
import queue
import secrets
import socket
import ssl
import statistics
import threading
import time

import av
import numpy as np
from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtGui import QImage

from . import protocol as P
from .i18n import tr
from .recorder import Recorder

try:
    import sounddevice as sd
except Exception:  # no PortAudio: work without sound
    sd = None

AV_CODEC_FLAG_LOW_DELAY = 1 << 19
MAX_BACKLOG = 120      # frames in the queue after which we jump to a recent keyframe
MAX_READY = 30         # decoded frames that wait for their time
HANDSHAKE_TIMEOUT = 10  # the phone creates its certificate on the first connection, s
APPROVAL_TIMEOUT = 75  # the phone waits 60 s for an answer, then closes the connection itself


def pc_key() -> bytes:
    """Random key of this PC; created once and kept in the settings."""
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
    """A small jitter buffer on top of sounddevice with a latency cap."""

    def __init__(self, sample_rate: int = P.AUDIO_SAMPLE_RATE, channels: int = P.AUDIO_CHANNELS):
        self.sample_rate = sample_rate
        self.channels = channels
        bps = sample_rate * channels * 2
        self.START_BYTES = bps * 40 // 1000     # start playing once 40 ms are buffered
        self.MAX_BYTES = bps * 250 // 1000      # over 250 ms means we lag behind: cut it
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
            self.error = tr("sound_unavailable", reason="PortAudio")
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
        except Exception as e:  # no output device and the like
            self.error = tr("sound_unavailable", reason=e)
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
                    self._playing = False  # the buffer ran dry: fill it up again
                chunk = None
        if chunk is None or self.muted or self.volume <= 0:
            outdata[:] = b"\x00" * need
            return
        if self.volume < 0.999:
            samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) * self.volume
            chunk = samples.astype(np.int16).tobytes()
        outdata[:] = chunk


class OpusDecoder:
    """Opus packets to 16-bit PCM."""

    def __init__(self):
        self._ctx = av.CodecContext.create("opus", "r")
        self._ctx.sample_rate = P.AUDIO_SAMPLE_RATE
        self._ctx.layout = "stereo"

    def decode(self, packet: bytes) -> bytes:
        try:
            frames = self._ctx.decode(av.Packet(packet))
        except av.error.FFmpegError:
            return b""
        # float planes, one per channel -> interleaved int16
        return b"".join((np.clip(f.to_ndarray(), -1, 1) * 32767).astype("<i2").T.tobytes() for f in frames)


class Pacer:
    """Decides when to show each frame, so that uneven delivery over Wi-Fi does not look like stutter.

    A frame is due at its capture time plus the fastest recent trip plus a small delay. The delay follows
    the network: a few milliseconds when it is steady, up to MAX_DELAY when frames come in bunches.
    Times come from perf_counter(): on Windows monotonic() moves in steps of 16 ms, a whole frame.
    """

    MAX_DELAY = 0.13   # s; a phone that looks for other Wi-Fi networks is silent for 0.1 to 0.125 s
    WINDOW = 4.0       # how long we remember the trips, s

    def __init__(self):
        self.delay = 0.0
        self.refresh_rate = 60.0           # of the PC's screen
        self._trips = collections.deque()  # (arrival, arrival - capture)
        self._lock = threading.Lock()      # the network and decoding threads both use the trips
        self._last = None                  # capture time of the last frame passed for display

    def arrived(self, now: float, pts: float):
        trip = now - pts
        with self._lock:
            if self._trips and abs(trip - self._trips[-1][1]) > 5:  # another clock: the phone restarted its video
                self._trips.clear()
                self._last = None
            self._trips.append((now, trip))
            while now - self._trips[0][0] > self.WINDOW:
                self._trips.popleft()

    def due(self, pts: float) -> float:
        with self._lock:
            trips = sorted(t for _, t in self._trips)
        if not trips:
            return 0.0
        # A hiccup longer than MAX_DELAY cannot be hidden, so it does not count: it must not slow down what follows.
        trips = [t for t in trips if t - trips[0] <= self.MAX_DELAY]
        late = trips[int(len(trips) * 0.97)] - trips[0]
        self.delay = min(self.MAX_DELAY, max(late, self.delay - 0.001))  # up at once, down slowly
        return pts + trips[0] + self.delay

    @property
    def late(self) -> float:
        return 1 / self.refresh_rate

    def wanted(self, pts: float) -> bool:
        """False if the PC's screen cannot show this frame because it is too close to the previous one.

        A 60 Hz screen gets every second frame of a 120 Hz phone, a 120 Hz screen gets them all.
        """
        if self._last is not None and 0 <= pts - self._last < 0.6 / self.refresh_rate:
            return False
        self._last = pts
        return True


class NetworkMeter:
    """Finds the bitrate at which the picture recovers quickly from the network's pauses.

    The phone does not notice that frames come late: its socket buffer hides pauses of 0.1 s. Here we see
    them. How fast late frames catch up is what the network can really carry, and the more often it
    pauses, the more of that has to stay free.
    """

    WINDOW = 6.0       # s
    LATE = 0.03        # s later than the fastest frame: the network is catching up
    PAUSE = 0.05       # s without a frame, and the next one is late
    CATCH_UP = 0.06    # s to deliver everything that a pause has held back

    def __init__(self):
        self._frames = collections.deque()  # (arrival, arrival - capture, bytes)
        self.pauses = 0  # seen in the last WINDOW; bitrate() counts them

    def arrived(self, now: float, pts: float, size: int):
        trip = now - pts
        if self._frames and abs(trip - self._frames[-1][1]) > 5:  # another clock: the phone restarted its video
            self._frames.clear()
        self._frames.append((now, trip, size))
        while now - self._frames[0][0] > self.WINDOW:
            self._frames.popleft()

    def bitrate(self) -> int:
        """Bits per second, or 0 if the network keeps up and needs no limit."""
        self.pauses = 0
        if not self._frames:
            return 0
        late = min(trip for _, trip, _ in self._frames) + self.LATE
        pauses, received, seconds = [], 0, 0.0
        for (before, trip_before, _), (now, trip, size) in itertools.pairwise(self._frames):
            if trip < late:
                continue
            if now - before > self.PAUSE:
                pauses.append(now - before)
            elif trip_before >= late:
                received += size
                seconds += now - before
        self.pauses = len(pauses)
        if seconds < 0.3:
            return 0
        speed = received * 8 / seconds
        if len(pauses) < 2:  # a single hiccup says nothing about the next seconds
            return int(speed * 0.8)
        return int(speed * self.CATCH_UP / (self.CATCH_UP + statistics.median(pauses)))


class StreamClient(QObject):
    """Connects to the phone and emits frames through the frame_ready signal."""

    awaiting_approval = Signal()       # the phone is asking "Allow this PC?"
    connected = Signal(str, bool)      # phone name, whether there is sound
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
        self._socks = []   # the connection, and the second lane if the network needs it
        self._merge = threading.Lock()  # both lanes bring the same packets; guards the three fields below
        self._early = {}   # packets that came before an earlier one: number -> packet
        self._next = 0     # number of the next packet to handle
        self._received = 0  # bytes since the last statistics
        self._stop = threading.Event()
        self._video_q: "queue.Queue[tuple[int, bytes, float] | None]" = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._frames = 0
        self._pacer = Pacer()
        self._meter = NetworkMeter()
        self._ready = collections.deque()  # decoded frames: (frame, capture time, when to show it)
        self._ready_changed = threading.Condition()
        self._opus = OpusDecoder()
        self._rec = None  # test builds only
        self.phone_stats = None  # latest numbers from the phone, see P.PHONE_STATS
        self.end_reason = 0  # why the phone ended the cast (P.END_*), 0 if it did not say

    # --- control ---
    def start(self):
        t = threading.Thread(target=self._net_loop, name="ccnc-net", daemon=True)
        d = threading.Thread(target=self._decode_loop, name="ccnc-decode", daemon=True)
        s = threading.Thread(target=self._show_loop, name="ccnc-show", daemon=True)
        self._threads = [t, d, s]
        for thread in self._threads:
            thread.start()

    def set_refresh_rate(self, hz: float):
        """Of the screen that shows the picture."""
        self._pacer.refresh_rate = max(hz, 30.0)

    def _screen_rate(self) -> int:
        return round(self._pacer.refresh_rate)

    def stop(self):
        self._stop.set()
        for sock in list(self._socks):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
        self._video_q.put(None)
        with self._ready_changed:
            self._ready_changed.notify_all()
        self.audio.stop()

    # --- network ---
    def _dial(self) -> ssl.SSLSocket:
        sock = socket.create_connection((self.host, self.port), timeout=5)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        sock = P.tls_wrap(sock)
        self._socks.append(sock)
        if self._stop.is_set():  # stop() may have missed this one
            sock.close()
        sock.settimeout(HANDSHAKE_TIMEOUT)
        sock.do_handshake()
        return sock

    def _second_lane(self, cert: bytes, key: bytes):
        """The same cast over one more connection. When a Wi-Fi packet is missing, everything after it in the
        same connection waits for about 0.1 s, and meanwhile the other connection brings the picture."""
        try:
            with self._dial() as sock:  # if we ever leave it, the phone ends the cast, and the first lane reports that
                if sock.getpeercert(binary_form=True) != cert:
                    return
                sock.sendall(P.build_hello(self.pc_name, key, lane=1))
                sock.settimeout(None)
                while not self._stop.is_set():
                    self._receive(*P.read_packet(sock))
        except (OSError, P.ProtocolError):
            pass  # the phone may refuse it: then there is only one lane

    def _receive(self, number: int, *packet):
        """Takes a packet from either lane and handles every packet once, in order."""
        with self._merge:
            self._rec.add("Q", time.perf_counter(), threading.current_thread().name, number, len(packet[-1]))
            if number < self._next:
                return
            self._received += len(packet[-1])
            self._early[number] = packet
            while self._next in self._early:
                self._handle(*self._early.pop(self._next))
                self._next += 1

    def _handle(self, ptype: int, pts: int, payload: bytes):
        if ptype == P.TYPE_AUDIO_PCM:
            self.audio.feed(payload)
        elif ptype == P.TYPE_AUDIO_OPUS:
            self.audio.feed(self._opus.decode(payload))
        elif ptype == P.TYPE_PHONE_STATS and len(payload) >= P.PHONE_STATS.size:
            self.phone_stats = P.PHONE_STATS.unpack_from(payload)
            self._rec.add("N", time.perf_counter(), *self.phone_stats)
        elif ptype in (P.TYPE_VIDEO_CONFIG, P.TYPE_VIDEO_FRAME, P.TYPE_VIDEO_KEYFRAME):
            pts /= 1e6
            if ptype != P.TYPE_VIDEO_CONFIG:
                now = time.perf_counter()
                self._pacer.arrived(now, pts)
                self._meter.arrived(now, pts, len(payload))
                self._rec.add("K" if ptype == P.TYPE_VIDEO_KEYFRAME else "F", now, pts, len(payload))
            self._video_q.put((ptype, payload, pts))
        elif ptype == P.TYPE_END and payload:
            self.end_reason = payload[0]

    def _net_loop(self):
        try:
            try:
                sock = self._dial()
            except (ssl.SSLError, ConnectionError) as e:  # versions before 1.0.0 do not speak TLS
                raise P.ProtocolError(tr("err_version")) if self._socks else e
            cert = sock.getpeercert(binary_form=True)
            key = P.peer_key(pc_key(), cert)
            screen_rate = self._screen_rate()
            sock.sendall(P.build_hello(self.pc_name, key) + P.build_message(P.PC_SCREEN_RATE, screen_rate))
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
                raise ConnectionError(tr("err_rejected"))
            sock.settimeout(None)
            has_audio = bool(flags & P.FLAG_AUDIO)
            if has_audio:
                self.audio.start()
            self.connected.emit(name, has_audio and self.audio.error is None)
            self._rec = Recorder()

            last_stats = last_limit = time.perf_counter()
            limit = 0
            lane = None
            while not self._stop.is_set():
                self._receive(*P.read_packet(sock))
                now = time.perf_counter()
                if now - last_limit >= 0.5:
                    last_limit = now
                    with self._merge:
                        old, limit = limit, self._meter.bitrate() // 1000
                        pauses = self._meter.pauses
                    if pauses >= 2 and lane is None:
                        lane = threading.Thread(target=self._second_lane, args=(cert, key), name="ccnc-lane", daemon=True)
                        lane.start()
                    if limit != old:
                        sock.sendall(P.build_message(P.PC_BITRATE_LIMIT, limit))
                        self._rec.add("L", now, limit)
                    old, screen_rate = screen_rate, self._screen_rate()
                    if screen_rate != old:
                        sock.sendall(P.build_message(P.PC_SCREEN_RATE, screen_rate))
                if now - last_stats >= 1.0:
                    dt = now - last_stats
                    fps = self._frames / dt
                    self._frames = 0
                    self.stats.emit(tr("stats", fps=fps, mbps=self._received * 8 / dt / 1e6)
                                    + tr("stats_delay", ms=self._pacer.delay * 1000)
                                    + self._phone_text() + (" · 2 lanes" if lane else "") + " · REC")
                    self._received = 0
                    last_stats = now
        except Exception as e:
            if not self._stop.is_set():
                if isinstance(e, P.ProtocolError) or (isinstance(e, ConnectionError) and e.errno is None):
                    msg = str(e)  # our own readable messages
                else:
                    msg = tr("err_no_answer")
                self.failed.emit(msg)
        finally:
            if self._rec is not None:
                self._rec.stop()
            self._video_q.put(None)
            if not self._stop.is_set():
                self.disconnected.emit()

    def _phone_text(self) -> str:
        if self.phone_stats is None:
            return ""
        mhz, dbm, link, fps, kbps, busy = self.phone_stats
        text = "\n" + tr("stats_phone", fps=fps, mbps=kbps / 1000, busy=busy)
        if mhz:
            text += f" · Wi-Fi {mhz / 1000:.1f} GHz, {dbm} dBm, {link} Mbps"
        return text

    # --- decoding ---
    def _decode_loop(self):
        ctx = av.CodecContext.create("h264", "r")
        try:
            ctx.flags |= AV_CODEC_FLAG_LOW_DELAY
        except Exception:
            pass
        try:
            ctx.thread_type = "SLICE"  # no one-frame delay, unlike FRAME threads
        except Exception:
            pass
        config = b""
        started = False
        backlog = collections.deque()  # taken from the queue but not decoded yet
        while not self._stop.is_set():
            if not backlog:
                backlog.append(self._video_q.get())
            if self._video_q.qsize() > MAX_BACKLOG:
                self._skip_to_keyframe(backlog)
            item = backlog.popleft()
            if item is None:
                break
            ptype, data, pts = item
            if ptype == P.TYPE_VIDEO_CONFIG:
                config = data
                continue
            if not started and ptype != P.TYPE_VIDEO_KEYFRAME:
                continue
            started = True
            if ptype == P.TYPE_VIDEO_KEYFRAME:
                data = config + data
            # Never drop frames while waiting for a keyframe: a still phone screen sends
            # no new ones, and the picture would freeze. So decode everything, even after an error.
            try:
                frames = ctx.decode(av.Packet(data))
            except av.error.FFmpegError:
                continue
            if frames:
                with self._ready_changed:
                    self._ready.append((frames[-1], pts, self._pacer.due(pts)))
                    while len(self._ready) > MAX_READY:
                        self._ready.popleft()
                    self._ready_changed.notify_all()

    def _show_loop(self):
        """Shows decoded frames on time. A separate thread, so that waiting does not hold up the decoder."""
        while True:
            with self._ready_changed:
                self._ready_changed.wait_for(lambda: self._ready or self._stop.is_set())
                if self._stop.is_set():
                    return
                frame, pts, due = self._ready.popleft()
            # Not Event.wait(): on Windows it oversleeps by up to 16 ms, a whole frame.
            time.sleep(max(0.0, due - time.perf_counter()))
            with self._ready_changed:
                # Late by a whole refresh of the screen: the newest due frame wins.
                while self._ready and self._ready[0][2] <= time.perf_counter() - self._pacer.late:
                    frame, pts, due = self._ready.popleft()
                if not self._pacer.wanted(pts):
                    # Too close to the previous frame. It is still shown if the screen has stopped and no newer one comes.
                    if self._ready_changed.wait_for(lambda: self._ready or self._stop.is_set(), 0.03):
                        continue
            img = self._to_qimage(frame)
            if img is not None:
                self._frames += 1
                self.frame_ready.emit(img)
                if self._rec is not None:
                    self._rec.add("S", time.perf_counter(), pts, self._pacer.delay * 1000)

    def _skip_to_keyframe(self, backlog: collections.deque):
        """Even decoding cannot keep up: jump to the latest keyframe if it has already arrived."""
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
            bgra = frame.reformat(format="bgra")
            plane = bgra.planes[0]
            # RGB32 is what Qt paints fastest. copy() detaches the picture from the FFmpeg buffer.
            return QImage(memoryview(plane), bgra.width, bgra.height, plane.line_size, QImage.Format.Format_RGB32).copy()
        except Exception:
            return None
