"""An example without a phone: a drawn phone screen with a quiet melody.

DemoClient has the same signals as StreamClient, so the window treats it like a real phone.
"""
import math
import time

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter

from .protocol import AUDIO_SAMPLE_RATE
from .stream import AudioPlayer
from .ui import FONT

FPS = 30
WIDTH, HEIGHT = 720, 1560
NOTES = (261.63, 329.63, 392.00, 523.25, 392.00, 329.63)  # C major arpeggio
NOTE_SECONDS = 0.5
AUDIO_LEAD = 0.1  # how much sound to prepare ahead, s
TILES = ("#3DDBC8", "#5B8DEF", "#F2A65A", "#E4677A", "#8C7AE6", "#4CB36B", "#E8C547", "#6C7A89")


def melody(start: int, count: int) -> bytes:
    """count stereo samples from position start: soft notes that fade out."""
    t = np.arange(start, start + count) / AUDIO_SAMPLE_RATE
    note = (t / NOTE_SECONDS).astype(int)
    since = t - note * NOTE_SECONDS
    wave = np.sin(2 * math.pi * np.take(NOTES, note % len(NOTES)) * since)
    envelope = np.minimum(since / 0.01, 1) * np.exp(-5 * since) * np.minimum((NOTE_SECONDS - since) / 0.02, 1)
    return np.repeat((wave * envelope * 5000).astype("<i2"), 2).tobytes()


def draw(t: float) -> QImage:
    """The phone's screen t seconds after the start."""
    img = QImage(WIDTH, HEIGHT, QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    sky = QLinearGradient(0, 0, WIDTH, HEIGHT)
    sky.setColorAt(0, QColor("#1C2A3F"))
    sky.setColorAt(1, QColor("#0F4C4A"))
    p.fillRect(img.rect(), sky)
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(3):  # slow waves behind the clock
        p.setBrush(QColor(61, 219, 200, 28))
        r = 190 + 110 * i + 14 * math.sin(t * 1.5 - i)
        p.drawEllipse(QPointF(WIDTH / 2, 390), r, r)

    font = QFont(FONT)
    font.setPixelSize(150)
    font.setWeight(QFont.Weight.DemiBold)
    p.setFont(font)
    p.setPen(QColor("#F1F3F6"))
    p.drawText(QRectF(0, 290, WIDTH, 200), Qt.AlignmentFlag.AlignCenter, time.strftime("%H:%M"))

    p.setPen(Qt.PenStyle.NoPen)
    for i, color in enumerate(TILES):  # app icons light up in turn
        x, y = 68 + 156 * (i % 4), 820 + 170 * (i // 4)
        grow = 8 * max(0.0, math.cos(2 * math.pi * (t / 4 - i / len(TILES)))) ** 8
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(x - grow, y - grow, 116 + 2 * grow, 116 + 2 * grow), 32, 32)

    p.setBrush(QColor(255, 255, 255, 30))  # music player with bars that follow the melody
    p.drawRoundedRect(QRectF(48, 1240, WIDTH - 96, 210), 44, 44)
    note, since = int(t / NOTE_SECONDS), t % NOTE_SECONDS
    p.setBrush(QColor("#3DDBC8"))
    for i in range(24):
        distance = abs(i - 4 * (note % len(NOTES)) - 1.5)
        level = 14 + 110 * math.exp(-5 * since) * math.exp(-(distance / 3) ** 2)
        p.drawRoundedRect(QRectF(92 + 23 * i, 1345 - level / 2, 11, level), 5.5, 5.5)
    p.end()
    return img


class DemoClient(QObject):
    awaiting_approval = Signal()
    connected = Signal(str, bool)
    frame_ready = Signal(QImage)
    stats = Signal(str)
    failed = Signal(str)
    disconnected = Signal()

    def __init__(self, name: str):
        super().__init__()
        self.name = name
        self.audio = AudioPlayer()
        self.end_reason = 0
        self._started = 0.0
        self._samples = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def start(self):
        self.audio.start()
        self._started = time.monotonic()
        self._timer.start(1000 // FPS)
        QTimer.singleShot(0, lambda: self.connected.emit(self.name, self.audio.error is None))

    def set_refresh_rate(self, hz: float):
        pass  # FPS is enough for the example on any screen

    def stop(self):
        self._timer.stop()
        self.audio.stop()

    def _tick(self):
        t = time.monotonic() - self._started
        due = int((t + AUDIO_LEAD) * AUDIO_SAMPLE_RATE) - self._samples
        if due > AUDIO_SAMPLE_RATE:  # the PC was asleep: do not catch up
            self._samples += due
        elif due > 0 and self.audio.error is None:
            self.audio.feed(melody(self._samples, due))
            self._samples += due
        self.frame_ready.emit(draw(t))
