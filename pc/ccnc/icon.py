"""The CCnC icon (same as pc/assets/ccnc.svg), drawn in code.

This way the window icon needs no data files inside the EXE.
"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

_BG = QColor("#1C1F26")
_FG = QColor("#E9ECF1")
_ACCENT = QColor("#3DDBC8")
_GAP = 40  # half the angle of the gap in the letter C, in degrees


def _pixmap(size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 108, size / 108)
    bg = QPainterPath()
    bg.addRoundedRect(QRectF(0, 0, 108, 108), 24, 24)
    p.fillPath(bg, _BG)
    for r, color in ((29, _FG), (19.5, _FG), (10, _ACCENT)):
        pen = QPen(color, 5)
        pen.setCapStyle(Qt.FlatCap)
        p.setPen(pen)
        p.drawArc(QRectF(50 - r, 54 - r, 2 * r, 2 * r), _GAP * 16, (360 - 2 * _GAP) * 16)
    p.fillRect(QRectF(74, 51, 6, 6), _ACCENT)
    p.end()
    return pm


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(_pixmap(size))
    return icon
