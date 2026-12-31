"""The look of CCnC: colours, font and custom widgets.

The arcs of the icon double as an indicator: they show what is happening right now.
"""
import math
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontDatabase, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel, QScrollArea, QSizePolicy, QWidget

TEAL = "#3DDBC8"
ON_TEAL = "#0D2421"
FONT = "Onest"

DARK = dict(bg="#1C1F26", card="#272B34", hover="#323743", line="#3A404C", ink="#F1F3F6",
            muted="#A9B0BD", link="#6FE7D8", stage="#13151A", off="#747C8A")
LIGHT = dict(bg="#FFFFFF", card="#F1F2F4", hover="#E4E6EA", line="#C9CDD4", ink="#1C1F26",
             muted="#575E6B", link="#0A6E63", stage="#1C1F26", off="#8A909B")

_STYLE = """
* {{ font-family: "Onest", "Segoe UI", sans-serif; font-size: 15px; }}
QMainWindow, #home {{ background: {bg}; }}
QLabel, PhoneGlyph {{ color: {ink}; background: transparent; }}
QLabel#h1 {{ font-size: 32px; font-weight: 700; }}
QLabel#body, QLabel#small {{ color: {muted}; font-size: 16px; }}
QLabel#small {{ font-size: 14px; }}
QLabel#step {{ font-size: 17px; }}
QLabel#deviceName {{ font-size: 18px; font-weight: 600; }}
#card {{ background: {card}; border-radius: 16px; }}
QPushButton {{ background: {card}; color: {ink}; border: 2px solid transparent; border-radius: 12px;
    padding: 0 22px; min-height: 44px; font-size: 16px; font-weight: 600; }}
QPushButton:hover {{ background: {hover}; }}
QPushButton:focus {{ border-color: {ink}; }}
QPushButton:disabled {{ color: {off}; }}
QPushButton#primary {{ background: #3DDBC8; color: #0D2421; }}
QPushButton#primary:hover {{ background: #62E5D5; }}
QPushButton#primary:disabled {{ background: {card}; color: {off}; }}
QPushButton#link {{ background: transparent; color: {link}; border-radius: 6px; padding: 0 2px;
    font-size: 15px; font-weight: 500; text-decoration: underline; text-align: left; }}
QPushButton#link:focus {{ border-color: {link}; }}
#segment {{ background: {card}; border-radius: 13px; }}
#segment QPushButton {{ background: transparent; color: {muted}; border-radius: 9px; padding: 0;
    min-height: 36px; min-width: 108px; font-size: 15px; font-weight: 500; }}
#segment QPushButton:hover {{ color: {ink}; }}
#segment QPushButton:focus {{ border-color: {link}; }}
#segment QPushButton:checked {{ background: {ink}; color: {bg}; font-weight: 600; }}
QLineEdit, QComboBox {{ background: {card}; color: {ink}; border: 2px solid transparent; border-radius: 12px;
    padding: 0 14px; min-height: 44px; selection-background-color: #3DDBC8; selection-color: #0D2421; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {link}; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox QAbstractItemView {{ background: {card}; color: {ink}; border: 1px solid {line};
    selection-background-color: {hover}; selection-color: {ink}; }}
QScrollArea, #devices, #page {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {off}; border-radius: 3px; min-height: 32px; margin-left: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{ background: {card}; color: {ink}; border: 1px solid {line}; padding: 4px 8px; }}
#viewer {{ background: #1C1F26; }}
#viewer QLabel#stats {{ color: #A9B0BD; font-size: 13px; }}
#viewer QPushButton {{ background: #272B34; color: #F1F3F6; }}
#viewer QPushButton:hover {{ background: #323743; }}
#viewer QPushButton:focus {{ border-color: #F1F3F6; }}
QSlider {{ min-height: 28px; background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: #4A505D; }}
QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: #3DDBC8; }}
QSlider::sub-page:horizontal:disabled {{ background: #4A505D; }}
QSlider::handle:horizontal {{ width: 16px; margin: -6px 0; border-radius: 8px; background: #F1F3F6; }}
QSlider::handle:horizontal:focus {{ background: #3DDBC8; }}
QSlider::handle:horizontal:disabled {{ background: #747C8A; }}
"""


def style(colors: dict) -> str:
    return _STYLE.format(**colors)


def load_fonts():
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    for f in sorted((root / "ccnc" / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))


def animations_enabled() -> bool:
    """Respects the Windows "Animation effects" setting."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        value = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0)
        return bool(value.value)
    except Exception:
        return True


class ArcStage(QWidget):
    """The three arcs of the icon and the square "screen". States: idle, search, found, error."""

    WIDTH = 360
    GAP = 40  # half the gap in the letter C, in degrees

    def __init__(self):
        super().__init__()
        self.state = "search"
        self.background = QColor(DARK["stage"])
        self._phase = 0.0
        self._animate = animations_enabled()
        self._timer = QTimer(self, interval=40, timeout=self._tick)

    def set_state(self, state: str):
        if state != self.state:
            self.state = state
            self._sync_timer()
            self.update()

    def set_background(self, color: str):
        self.background = QColor(color)
        self.update()

    def _tick(self):
        self._phase += 0.040 / 2.4
        self.update()

    def _sync_timer(self):
        run = self._animate and self.state == "search" and self.isVisible()
        if run != self._timer.isActive():
            self._phase = 0.0
            self._timer.start() if run else self._timer.stop()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_timer()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._sync_timer()

    def _opacity(self, index: int) -> float:
        if not self._timer.isActive():
            return 1.0
        t = max(0.0, self._phase - index * 0.125)
        return 0.675 + 0.325 * math.cos(2 * math.pi * t)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), self.background)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fit = self.width() / self.WIDTH  # in a narrow window the drawing shrinks together with its area
        p.translate(100 * fit, self.height() / 2)
        k = 8 * fit  # icon scale; draw the arcs large right away, otherwise Qt distorts small curves
        dim, grey = "#343A46", "#596070"
        outer, inner = {"idle": (dim, TEAL), "error": (dim, grey)}.get(self.state, ("#E9ECF1", TEAL))
        for i, (r, color) in enumerate(((10, inner), (19.5, outer), (29, outer))):
            pen = QPen(QColor(color), 5 * k)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setOpacity(self._opacity(i))
            box = QRectF(-r * k, -r * k, 2 * r * k, 2 * r * k)
            arc = QPainterPath()
            arc.arcMoveTo(box, self.GAP)
            arc.arcTo(box, self.GAP, 360 - 2 * self.GAP)
            p.drawPath(arc)
        p.setOpacity(1)
        p.scale(k, k)
        p.setPen(Qt.PenStyle.NoPen)
        p.translate(27, 0)
        if self.state == "found":  # the square has become a phone
            p.setBrush(QColor(TEAL))
            p.drawRoundedRect(QRectF(-3.45, -6.9, 6.9, 13.8), 1.2, 1.2)
            p.setBrush(QColor(ON_TEAL))
            p.drawRoundedRect(QRectF(-0.95, 5.2, 1.9, 0.5), 0.25, 0.25)
        elif self.state == "error":  # the square has dropped out
            p.translate(0, 12)
            p.rotate(18)
            p.fillRect(QRectF(-3, -3, 6, 6), QColor(grey))
        else:
            p.fillRect(QRectF(-3, -3, 6, 6), QColor(TEAL))


class SplitPage(QWidget):
    """Drawing on the left, content on the right. As the window shrinks, the drawing gets smaller first, then disappears."""

    SIDE = 480        # enough room for the content, with a margin
    MIN_STAGE = 160   # hide the drawing below this width

    def __init__(self, stage: QWidget, side: QWidget, name: str):
        super().__init__(objectName=name)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.stage, self.side = stage, side
        stage.setParent(self)
        side.setParent(self)

    def _arrange(self):
        room = min(ArcStage.WIDTH, self.width() - max(self.SIDE, self.side.minimumSizeHint().width()))
        width = room if room >= self.MIN_STAGE else 0
        self.stage.setVisible(width > 0)
        self.stage.setGeometry(0, 0, width, self.height())
        self.side.setGeometry(width, 0, self.width() - width, self.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()

    def event(self, event):
        if event.type() == QEvent.Type.LayoutRequest:  # the content changed, so the minimum window size may have changed
            self.updateGeometry()
            self._arrange()
        return super().event(event)

    def minimumSizeHint(self):
        return self.side.minimumSizeHint()

    def sizeHint(self):
        return self.side.sizeHint() + QSize(ArcStage.WIDTH, 0)


class PageScroll(QScrollArea):
    """Content that scrolls in a short window and is not cut off horizontally in a narrow one."""

    def __init__(self, page: QWidget):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        page.setObjectName(page.objectName() or "page")
        self.setWidget(page)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()
        return super().eventFilter(obj, event)

    def minimumSizeHint(self):
        bar = self.verticalScrollBar().sizeHint().width()
        return QSize(self.widget().minimumSizeHint().width() + bar, 120)


class PhoneGlyph(QWidget):
    """Phone outline in a device card."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(26, 40)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(self.palette().windowText().color(), 2.5, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap))
        p.drawRoundedRect(QRectF(2, 2, 22, 36), 5, 5)
        p.drawLine(QPointF(10, 32), QPointF(16, 32))


class ElidedLabel(QLabel):
    """One-line label: a long name is cut with an ellipsis."""

    def __init__(self, text: str, name: str):
        super().__init__(text, objectName=name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def paintEvent(self, _event):
        p = QPainter(self)
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        p.setPen(self.palette().windowText().color())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)


class ComboBox(QComboBox):
    """Drop-down list with a CCnC-style arrow (Qt style sheets hide the standard one)."""

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(self.palette().text().color(), 2, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        x, y = self.width() - 22, self.height() / 2
        p.drawPolyline([QPointF(x - 5, y - 2.5), QPointF(x, y + 2.5), QPointF(x + 5, y - 2.5)])


class IconButton(QAbstractButton):
    """Icon button on the viewer bar: sound, muted, full."""

    def __init__(self, icon: str, name: str):
        super().__init__()
        self.icon_name = icon
        self.setFixedSize(44, 44)
        self.set_name(name)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def set_name(self, name: str):
        self.setToolTip(name)
        self.setAccessibleName(name)

    def set_icon(self, icon: str):
        self.icon_name = icon
        self.update()

    def sizeHint(self):
        return QSize(44, 44)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isEnabled() and (self.underMouse() or self.isDown()):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#323743"))
            p.drawRoundedRect(self.rect(), 11, 11)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#F1F3F6"), 2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 11, 11)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#F1F3F6" if self.isEnabled() else "#747C8A"), 2, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.translate(11, 11)
        p.scale(22 / 24, 22 / 24)
        path = QPainterPath()

        def line(*pts):
            path.moveTo(*pts[0])
            for pt in pts[1:]:
                path.lineTo(*pt)

        if self.icon_name == "full":
            line((4, 9), (4, 4), (9, 4))
            line((20, 9), (20, 4), (15, 4))
            line((4, 15), (4, 20), (9, 20))
            line((20, 15), (20, 20), (15, 20))
        else:
            line((4, 9), (4, 15), (8, 15), (13, 19), (13, 5), (8, 9), (4, 9))
            if self.icon_name == "muted":
                line((17, 9.5), (22, 14.5))
                line((22, 9.5), (17, 14.5))
            else:
                for r in (4, 8):
                    box = QRectF(15 - r, 12 - r, 2 * r, 2 * r)
                    path.arcMoveTo(box, 50)
                    path.arcTo(box, 50, -100)
        p.drawPath(path)
