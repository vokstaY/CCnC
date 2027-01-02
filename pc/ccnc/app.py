"""The CCnC window for the PC."""
import html
import sys
import threading
import time

from PySide6.QtCore import QLibraryInfo, QObject, QPoint, QRect, QSettings, Qt, QTimer, QTranslator, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QImage, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton,
    QSizePolicy, QSlider, QStackedWidget, QVBoxLayout, QWidget,
)

from . import __version__
from . import airplay, i18n
from .demo import DemoClient
from .discovery import Device, discover
from .i18n import tr
from .icon import app_icon
from .protocol import END_LOCKED, STREAM_PORT
from .stream import StreamClient
from .ui import DARK, FONT, LIGHT, ArcStage, ComboBox, ElidedLabel, IconButton, PageScroll, PhoneGlyph, SplitPage, load_fonts, style

APP_TITLE = "CCnC"
HOME_SIZE = (880, 600)
PHONE_APP_URL = "https://github.com/vokstaY/CCnC/releases/latest"
SCREEN_GAP = 16  # margin between the viewer window and the screen edges
ANDROID, IPHONE = 0, 1


def keep_inside(rect: QRect, area: QRect) -> QPoint:
    """Top left corner that keeps the window inside the screen's work area."""
    x = max(area.left(), min(rect.left(), area.right() - rect.width() + 1))
    y = max(area.top(), min(rect.top(), area.bottom() - rect.height() + 1))
    return QPoint(x, y)


def label(text: str = "", name: str = "body") -> QLabel:
    w = QLabel(text, objectName=name)
    w.setWordWrap(True)
    return w


def button(text: str, slot, name: str = "") -> QPushButton:
    b = QPushButton(text, objectName=name)
    b.clicked.connect(lambda: slot())
    b.setAutoDefault(True)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # the focus frame is needed for keyboard use
    if name == "link":
        b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def text_page(*items, spacing: int = 16) -> QWidget:
    """Page with centred content; the last item may be a link at the bottom."""
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    foot = items[-1] if isinstance(items[-1], QPushButton) and items[-1].objectName() == "link" else None
    lay.addStretch(1)
    for it in items[:-1] if foot else items:
        if isinstance(it, QHBoxLayout):
            lay.addLayout(it)
        else:
            lay.addWidget(it)
    lay.addStretch(1)
    if foot:
        lay.addWidget(foot, 0, Qt.AlignmentFlag.AlignLeft)
    return PageScroll(page)


def button_row(*buttons) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(12)
    for b in buttons:
        row.addWidget(b)
    row.addStretch(1)
    return row


class VideoView(QWidget):
    """Draws the last frame, keeping its aspect ratio."""

    double_clicked = Signal()

    def __init__(self):
        super().__init__()
        self._image: QImage | None = None
        self.message = ""
        self.setMinimumSize(200, 200)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def set_image(self, img: QImage):
        self._image = img
        self.update()

    def clear(self, message: str):
        self._image = None
        self.message = message
        self.update()

    def frame_size(self):
        return None if self._image is None else self._image.size()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#000000" if self._image else "#13151A"))
        if self._image is None:
            p.setPen(QColor("#F1F3F6"))
            font = QFont(FONT)
            font.setPixelSize(20)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            p.drawText(self.rect().adjusted(24, 24, -24, -24), flags, self.message)
            return
        size = self._image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        x = (self.width() - size.width()) // 2
        y = (self.height() - size.height()) // 2
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRect(QPoint(x, y), size), self._image)

    def mouseDoubleClickEvent(self, _event):
        self.double_clicked.emit()


class DiscoveryWorker(QObject):
    """Looks for phones in the background at regular intervals."""

    found = Signal(list)

    def __init__(self):
        super().__init__()
        self._busy = False

    def scan(self, extra_hosts=()):
        if self._busy:
            return
        self._busy = True

        def run():
            try:
                self.found.emit(discover(1.0, tuple(extra_hosts)))
            except RuntimeError:
                pass  # the program was closed during the search, and this object is already gone
            finally:
                self._busy = False

        threading.Thread(target=run, daemon=True).start()


class MainWindow(QMainWindow):
    diag_ready = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(*HOME_SIZE)
        self.settings = QSettings("CCnC", "CCnC")
        self.client: StreamClient | None = None
        self._resized_for_video = False
        self._landscape = False
        self._viewer_placed = False   # the viewer window has already been placed
        self._home_pos: QPoint | None = None  # where the home screen was before casting
        self._devices: list[Device] = []
        self._missed_scans = 0
        self._last_target: tuple[str, int] | None = None
        self._stage_states = {ANDROID: "search", IPHONE: "idle"}
        self.airplay_view = False     # the window is showing an iPhone now
        self._airplay_client = "iPhone"

        self.airplay = airplay.AirPlayReceiver()
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.home = self._build_home_page()
        self.viewer = self._build_viewer_page()
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.viewer)
        self.stack.currentChanged.connect(self._sync_page_sizes)
        self._sync_page_sizes(0)

        self.discovery = DiscoveryWorker()
        self.discovery.found.connect(self._on_devices)
        self.scan_timer = QTimer(self, interval=2500, timeout=self._scan)
        self.scan_timer.start()
        self._scan()

        self.airplay.state_changed.connect(self._on_airplay_state)
        self.diag_ready.connect(self._on_diag_ready)
        self._fill_networks()
        self._on_airplay_state(airplay.OFF, "")
        self.airplay_idle = QTimer(self, interval=500, timeout=self._check_airplay_idle)
        self.airplay_idle.start()
        if self.airplay.available and self.settings.value("airplay_enabled", "false") == "true":
            self.airplay.start()
        self._show_tab(IPHONE if self.settings.value("tab", "android") == "iphone" else ANDROID)

        hints = QApplication.styleHints()
        hints.colorSchemeChanged.connect(lambda _: self._apply_theme())
        self._apply_theme()

        fs = QAction(self, shortcut=QKeySequence("F11"), triggered=self.toggle_fullscreen)
        esc = QAction(self, shortcut=QKeySequence("Escape"), triggered=self._exit_fullscreen)
        self.addAction(fs)
        self.addAction(esc)
        self.stack.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.stack.setFocus()

    def _apply_theme(self):
        light = QApplication.styleHints().colorScheme() == Qt.ColorScheme.Light
        colors = LIGHT if light else DARK
        QApplication.instance().setStyleSheet(style(colors))
        self.stage.set_background(colors["stage"])

    def _sync_page_sizes(self, index: int):
        """A hidden page must not keep the window from shrinking to a portrait video."""
        for i in range(self.stack.count()):
            policy = QSizePolicy.Policy.Preferred if i == index else QSizePolicy.Policy.Ignored
            self.stack.widget(i).setSizePolicy(policy, policy)

    # ---------- home screen ----------
    def _build_home_page(self) -> QWidget:
        self.stage = ArcStage()
        side_widget = QWidget()
        side = QVBoxLayout(side_widget)
        side.setContentsMargins(44, 28, 44, 24)
        side.setSpacing(16)
        segment = QWidget(objectName="segment")
        segment.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        row = QHBoxLayout(segment)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(4)
        self.tabs = QButtonGroup(self)
        for i, name in ((ANDROID, "Android"), (IPHONE, "iPhone")):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.tabs.addButton(b, i)
            row.addWidget(b)
        self.tabs.idClicked.connect(self._tab_clicked)
        side.addWidget(segment, 0, Qt.AlignmentFlag.AlignLeft)

        self.sections = QStackedWidget()
        self.sections.setMinimumHeight(260)
        self.android = QStackedWidget()
        self.iphone = QStackedWidget()
        self._build_android_pages()
        self._build_iphone_pages()
        self.sections.addWidget(self.android)
        self.sections.addWidget(self.iphone)
        side.addWidget(self.sections, 1)
        return SplitPage(self.stage, side_widget, "home")

    def _build_android_pages(self):
        self.notice = label("", "step")
        self.notice.hide()
        self.search_page = text_page(
            self.notice,
            label(tr("search_title"), "h1"),
            label(tr("search_step")),
            label(tr("search_network")),
            button(tr("no_phone"), self._show_android_help, "link"),
        )

        self.found_title = label(tr("found_one"), "h1")
        self.devices_box = QWidget(objectName="devices")
        self.devices_layout = QVBoxLayout(self.devices_box)
        self.devices_layout.setContentsMargins(0, 0, 0, 0)
        self.devices_layout.setSpacing(10)
        self.devices_scroll = PageScroll(self.devices_box)
        self.found_page = text_page(
            self.found_title,
            self.devices_scroll,
            label(tr("found_text")),
            button(tr("other_phone"), self._show_android_help, "link"),
        )

        self.ip_edit = QLineEdit(self.settings.value("last_ip", ""))
        self.ip_edit.setPlaceholderText(tr("ip_example"))
        self.ip_edit.setAccessibleName(tr("ip_label"))
        self.ip_edit.returnPressed.connect(self._connect_manual)
        ip_row = QHBoxLayout()
        ip_row.setSpacing(12)
        ip_row.addWidget(self.ip_edit, 1)
        ip_row.addWidget(button(tr("connect"), self._connect_manual, "primary"))
        self.android_help = text_page(
            label(tr("help_title"), "h1"),
            label(tr("help_wifi")),
            label(tr("help_cable")),
            label(tr("help_address")),
            ip_row,
            button_row(button(tr("get_app"), lambda: QDesktopServices.openUrl(QUrl(PHONE_APP_URL)), "link")),
            button_row(button(tr("demo"), self._show_demo, "link")),
            button(tr("back"), self._refresh_android, "link"),
            spacing=12,
        )

        self.failed_text = label()
        self.failed_page = text_page(
            label(tr("failed_title"), "h1"),
            self.failed_text,
            button_row(button(tr("retry"), self._retry, "primary"), button(tr("back"), self._refresh_android)),
            button(tr("no_phone"), self._show_android_help, "link"),
        )
        for p in (self.search_page, self.found_page, self.android_help, self.failed_page):
            self.android.addWidget(p)

    def _build_iphone_pages(self):
        self.iphone_off = text_page(
            label(tr("iphone_off_title"), "h1"),
            label(tr("iphone_off_text")),
            button_row(button(tr("turn_on"), self._enable_airplay, "primary")),
        )
        self.iphone_starting = text_page(
            label(tr("iphone_starting_title"), "h1"),
            label(tr("firewall_note")),
        )
        self.iphone_note = label()
        self.iphone_ready = text_page(
            label(tr("iphone_ready_title"), "h1"),
            label(tr("iphone_step1"), "step"),
            label(tr("iphone_step2"), "step"),
            label(tr("iphone_step3", name=html.escape(self.airplay.name)), "step"),
            self.iphone_note,
            button(tr("iphone_no_pc"), self._show_iphone_help, "link"),
            spacing=12,
        )
        self.iphone_connected_title = label(tr("client_connected", name="iPhone"), "h1")
        self.iphone_connected_title.setTextFormat(Qt.TextFormat.PlainText)
        self.iphone_connected = text_page(self.iphone_connected_title, label(tr("waiting_picture")))

        self.iphone_error_text = label()
        self.log_btn = button(tr("copy_report"), self._copy_airplay_log)
        self.iphone_error = text_page(
            label(tr("iphone_error_title"), "h1"),
            self.iphone_error_text,
            button_row(button(tr("retry"), self._enable_airplay, "primary"), self.log_btn),
            label(tr("android_works")),
        )
        self.iphone_missing = text_page(
            label(tr("iphone_missing_title"), "h1"),
            label(tr("iphone_missing_text")),
            label(tr("android_works")),
        )

        self.network_combo = ComboBox()
        self.network_combo.setAccessibleName(tr("network"))
        # a long network name must not stretch the window
        self.network_combo.setSizeAdjustPolicy(ComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.network_combo.setMinimumContentsLength(16)
        self.network_combo.activated.connect(self._network_changed)
        self.help_log_btn = button(tr("copy_report"), self._copy_airplay_log)
        self.iphone_help = text_page(
            label(tr("iphone_help_title"), "h1"),
            label(tr("iphone_help_wifi")),
            label(tr("iphone_help_networks")),
            self.network_combo,
            button_row(self.help_log_btn, button(tr("iphone_disable"), self._disable_airplay)),
            label(tr("version", version=__version__), "small"),
            button(tr("back"), self._refresh_iphone, "link"),
            spacing=12,
        )
        for p in (self.iphone_off, self.iphone_starting, self.iphone_ready, self.iphone_connected,
                  self.iphone_error, self.iphone_missing, self.iphone_help):
            self.iphone.addWidget(p)

    def _set_stage(self, tab: int, state: str):
        self._stage_states[tab] = state
        self.stage.set_state(self._stage_states[self.sections.currentIndex()])

    def _show_tab(self, tab: int):
        self.tabs.button(tab).setChecked(True)
        self.sections.setCurrentIndex(tab)
        self.stage.set_state(self._stage_states[tab])

    def _tab_clicked(self, tab: int):
        self.settings.setValue("tab", "iphone" if tab == IPHONE else "android")
        first_time = self.settings.value("airplay_enabled") is None
        self._show_tab(tab)
        # Choosing iPhone turns casting on; if the person turned it off, do not turn it on for them.
        if tab == IPHONE and first_time and self.airplay.available:
            self._enable_airplay()

    # ---------- Android: discovery and connection ----------
    def _scan(self):
        if self.stack.currentIndex() != 0:
            return
        last = self.settings.value("last_ip", "")
        self.discovery.scan([last] if last else [])

    def _on_devices(self, devices: list[Device]):
        # One lost reply must not remove the phone from the screen.
        if self._devices and not devices and self._missed_scans < 1:
            self._missed_scans += 1
            return
        self._missed_scans = 0
        if devices == self._devices:
            return
        self._devices = devices
        self._fill_devices()
        if self.android.currentWidget() in (self.search_page, self.found_page):
            self._refresh_android()

    def _fill_devices(self):
        while self.devices_layout.count():
            w = self.devices_layout.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for d in self._devices:
            self.devices_layout.addWidget(self._device_card(d))
        n = len(self._devices)
        self.found_title.setText(tr("found_one") if n == 1 else tr("found_many"))
        self.devices_scroll.setFixedHeight(0 if not n else min(n, 2) * 98 - 10 + (40 if n > 2 else 0))

    def _device_card(self, d: Device) -> QWidget:
        card = QWidget(objectName="card")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        card.setFixedHeight(88)
        row = QHBoxLayout(card)
        row.setContentsMargins(22, 0, 20, 0)
        row.setSpacing(18)
        row.addWidget(PhoneGlyph())
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addStretch(1)
        name = ElidedLabel(d.name, "deviceName")
        name.setToolTip(f"{d.name}, {d.host}")
        texts.addWidget(name)
        texts.addWidget(QLabel(tr("device_busy") if d.busy else tr("device_ready"), objectName="small"))
        texts.addStretch(1)
        row.addLayout(texts, 1)
        show = button(tr("show"), lambda: self._connect(d.host, d.port), "primary")
        show.setAccessibleName(tr("show_name", name=d.name))
        show.setEnabled(not d.busy)
        row.addWidget(show)
        return card

    def _refresh_android(self):
        if self._devices:
            self.notice.hide()
        self.android.setCurrentWidget(self.found_page if self._devices else self.search_page)
        self._set_stage(ANDROID, "found" if self._devices else "search")

    def _show_android_help(self):
        self.android.setCurrentWidget(self.android_help)

    def _connect_manual(self):
        text = self.ip_edit.text().strip()
        if not text:
            self.ip_edit.setFocus()
            return
        host, _, port = text.partition(":")
        self._connect(host, int(port) if port.isdigit() else STREAM_PORT)

    def _retry(self):
        if self._last_target:
            self._connect(*self._last_target)

    # ---------- iPhone: AirPlay ----------
    def _fill_networks(self):
        saved = self.settings.value("airplay_ip", "")
        nets = airplay.lan_interfaces()
        self.network_combo.clear()
        for ip, name in nets:
            self.network_combo.addItem(f"{name}, {ip}", ip)
        if saved and saved not in [ip for ip, _ in nets]:
            self.network_combo.addItem(tr("network_gone", ip=saved), saved)
        idx = self.network_combo.findData(saved) if saved else 0
        self.network_combo.setCurrentIndex(max(idx, 0))
        self.airplay.ip = self.network_combo.currentData() or ""

    def _network_changed(self, _index: int):
        ip = self.network_combo.currentData() or ""
        self.settings.setValue("airplay_ip", ip)
        if ip != self.airplay.ip:
            self.airplay.ip = ip
            if self.airplay.running:
                self.airplay.restart()

    def _copy_airplay_log(self):
        for b in (self.log_btn, self.help_log_btn):
            b.setEnabled(False)
            b.setText(tr("collecting"))
        threading.Thread(target=lambda: self.diag_ready.emit(self.airplay.diagnostics()), daemon=True).start()

    def _on_diag_ready(self, text: str):
        QApplication.clipboard().setText(text)
        for b in (self.log_btn, self.help_log_btn):
            b.setEnabled(True)
            b.setText(tr("report_copied"))
        QTimer.singleShot(3000, lambda: [b.setText(tr("copy_report")) for b in (self.log_btn, self.help_log_btn)])

    def _enable_airplay(self):
        first_time = self.settings.value("airplay_enabled") is None
        self.settings.setValue("airplay_enabled", "true")
        self.iphone_note.setText(
            tr("firewall_note" if first_time else "iphone_no_app"))
        self._fill_networks()
        self.airplay.start()

    def _disable_airplay(self):
        self.settings.setValue("airplay_enabled", "false")
        self.airplay.stop()
        self._refresh_iphone()

    def _show_iphone_help(self):
        self._fill_networks()
        self.iphone.setCurrentWidget(self.iphone_help)

    def _refresh_iphone(self):
        page, stage = {
            airplay.STARTING: (self.iphone_starting, "search"),
            airplay.READY: (self.iphone_ready, "search"),
            airplay.CONNECTED: (self.iphone_connected, "found"),
            airplay.ERROR: (self.iphone_error, "error"),
        }.get(self.airplay.state, (self.iphone_off, "idle"))
        if not self.airplay.available:
            page, stage = self.iphone_missing, "idle"
        self.iphone.setCurrentWidget(page)
        self._set_stage(IPHONE, stage)

    def _on_airplay_state(self, state: str, detail: str):
        stream = self.airplay.stream
        if state == airplay.STARTING and stream is not None:
            stream.frame_ready.connect(self._on_airplay_frame)
            stream.stats.connect(self._on_airplay_stats)
            stream.audio.volume = self.volume.value() / 100
        if state == airplay.CONNECTED:
            self._airplay_client = detail or "iPhone"
            self.iphone_connected_title.setText(tr("client_connected", name=self._airplay_client))
            if self.airplay_view:
                self.setWindowTitle(self._airplay_client)
        if state == airplay.ERROR:
            # Details and the uxplay log go into the report, not onto the screen.
            self.iphone_error_text.setText(
                tr("iphone_error_cpu" if airplay.CPU_UNSUPPORTED in detail else "iphone_error_text"))
        if not self.iphone_note.text():
            self.iphone_note.setText(tr("iphone_no_app"))
        # Keep help open while the person is reading it (changing the network restarts the receiver).
        if self.iphone.currentWidget() is not self.iphone_help or state in (airplay.CONNECTED, airplay.ERROR):
            self._refresh_iphone()

    # ---------- viewer page ----------
    def _build_viewer_page(self) -> QWidget:
        page = QWidget(objectName="viewer")
        page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.video = VideoView()
        self.video.double_clicked.connect(self.toggle_fullscreen)
        lay.addWidget(self.video, 1)

        self.toolbar = QWidget()
        bar = QHBoxLayout(self.toolbar)
        bar.setContentsMargins(14, 8, 10, 8)
        bar.setSpacing(6)
        self.disconnect_btn = button(tr("finish"), self._disconnect_clicked)
        self.info_label = QLabel("", objectName="stats")
        self.info_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.info_label.hide()
        self.mute_btn = IconButton("sound", tr("mute"))
        self.mute_btn.clicked.connect(self._toggle_mute)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setAccessibleName(tr("volume"))
        self.volume.setRange(0, 100)
        self.volume.setValue(int(self.settings.value("volume", 100)))
        self.volume.setMinimumWidth(60)
        self.volume.setMaximumWidth(120)
        self.volume.valueChanged.connect(self._volume_changed)
        self.fullscreen_btn = IconButton("full", tr("fullscreen"))
        self.fullscreen_btn.clicked.connect(self.toggle_fullscreen)

        bar.addWidget(self.disconnect_btn)
        bar.addWidget(self.info_label, 1)
        bar.addStretch(1)
        bar.addWidget(self.mute_btn)
        bar.addWidget(self.volume, 2)
        bar.addWidget(self.fullscreen_btn)
        lay.addWidget(self.toolbar)
        return page

    def _set_sound_available(self, available: bool, reason: str = ""):
        self.mute_btn.setEnabled(available)
        self.volume.setEnabled(available)
        if available:
            self._sync_mute_button()
        else:
            self.mute_btn.set_icon("muted")
            self.mute_btn.set_name(reason or tr("sound_off_on_phone"))

    # ---------- iPhone (AirPlay) in the viewer ----------
    def _on_airplay_frame(self, img: QImage):
        if self.client is not None:
            return  # an Android phone is using the window
        if not self.airplay_view:
            self.airplay_view = True
            self.setWindowTitle(self._airplay_client)
            self.info_label.setText("")
            stream = self.airplay.stream
            err = stream.audio.error if stream else None
            self._set_sound_available(err is None, err or "")
            self._enter_viewer()
        self._on_frame(img)

    def _on_airplay_stats(self, text: str):
        if self.airplay_view:
            self._on_stats(text)

    def _check_airplay_idle(self):
        """The iPhone stopped mirroring: go back to the home screen."""
        if not self.airplay_view:
            return
        stream = self.airplay.stream
        idle = stream is None or time.monotonic() - stream.last_frame_time > 1.5
        if idle and self.airplay.state != airplay.CONNECTED:
            self._leave_airplay_view()

    def _leave_airplay_view(self):
        self.airplay_view = False
        self._remember_viewer_place()
        self._exit_fullscreen()
        self.stack.setCurrentIndex(0)
        self._restore_home_window()
        self._scan()

    def _disconnect_clicked(self):
        if self.airplay_view:
            self._leave_airplay_view()
            self.airplay.restart()  # drops the connection with the iPhone
        else:
            self._leave_viewer()
            self._refresh_android()

    def _audio(self):
        if self.client is not None:
            return self.client.audio
        if self.airplay_view and self.airplay.stream is not None:
            return self.airplay.stream.audio
        return None

    # ---------- connection ----------
    def _connect(self, host: str, port: int):
        self.settings.setValue("last_ip", host)
        self.ip_edit.setText(host)
        self._last_target = (host, port)
        self._open(StreamClient(host, port))

    def _show_demo(self):
        self._open(DemoClient(tr("demo_name")))

    def _open(self, c):
        self.airplay_view = False
        self.disconnect_phone(show_page=False)
        self.video.clear(tr("connecting"))
        self.info_label.setText("")
        self._enter_viewer()
        self.stack.setFocus()

        c.audio.volume = self.volume.value() / 100
        c.awaiting_approval.connect(lambda: self.video.clear(tr("tap_allow")))
        c.connected.connect(self._on_connected)
        c.frame_ready.connect(self._on_android_frame)
        c.stats.connect(self._on_stats)
        c.failed.connect(self._on_failed)
        c.disconnected.connect(self._on_disconnected)
        c.set_refresh_rate(self.screen().refreshRate())
        self.client = c
        c.start()

    def disconnect_phone(self, show_page: bool = True):
        if self.client is not None:
            c = self.client
            self.client = None
            for sig in (c.awaiting_approval, c.connected, c.frame_ready, c.stats, c.failed, c.disconnected):
                try:
                    sig.disconnect()
                except (RuntimeError, TypeError):
                    pass
            c.stop()
        if show_page:
            self._exit_fullscreen()
            self.stack.setCurrentIndex(0)
            self._scan()

    def _on_connected(self, name: str, has_audio: bool):
        self.setWindowTitle(name)
        self.video.clear(tr("client_connected", name=name) + ". " + tr("waiting_picture"))
        reason = self.client.audio.error if self.client else None
        self._set_sound_available(has_audio, reason or "")

    def _on_android_frame(self, img: QImage):
        self.client.set_refresh_rate(self.screen().refreshRate())  # the window may move to another screen
        self._on_frame(img)

    def _on_frame(self, img: QImage):
        self.video.set_image(img)
        landscape = img.width() > img.height()
        changed = not self._resized_for_video or landscape != self._landscape
        if changed and not self.isFullScreen() and not self.isMaximized():
            # fit the window to the picture on the first frame and when the phone rotates
            self._resized_for_video = True
            self._landscape = landscape
            self._fit_window_to(img.width(), img.height())

    def _fit_window_to(self, w: int, h: int):
        """Fits the window to the picture; the whole window stays on screen, above the taskbar."""
        center = self._viewer_center()
        area = (QApplication.screenAt(center) or self.screen()).availableGeometry()
        frame = self.frameGeometry().size() - self.size()  # window title bar and frame
        bar = self.toolbar.sizeHint().height()
        max_w = area.width() - frame.width() - 2 * SCREEN_GAP
        max_h = area.height() - frame.height() - bar - 2 * SCREEN_GAP
        scale = min(max_w / w, max_h / h, 1.0)
        self.resize(max(320, int(w * scale)), max(240, int(h * scale) + bar))
        rect = self.frameGeometry()
        rect.moveCenter(center)
        self.move(keep_inside(rect, area))

    def _viewer_center(self) -> QPoint:
        """Where to show it: in the same place on rotation, otherwise where the window was left last time."""
        if self._viewer_placed:
            return self.frameGeometry().center()
        self._viewer_placed = True
        saved = self.settings.value("viewer_center")
        if isinstance(saved, QPoint) and QApplication.screenAt(saved):
            return saved
        return self.screen().availableGeometry().center()

    def _enter_viewer(self):
        self._resized_for_video = False
        self._viewer_placed = False
        if self.stack.currentIndex() == 0 and not self.isMaximized():
            self._home_pos = self.pos()
        self.stack.setCurrentIndex(1)

    def _remember_viewer_place(self):
        if self._viewer_placed and not self.isMaximized() and not self.isFullScreen():
            self.settings.setValue("viewer_center", self.frameGeometry().center())
        self._viewer_placed = False

    def _restore_home_window(self):
        self.setWindowTitle(APP_TITLE)
        if self.isMaximized():
            return
        self.resize(*HOME_SIZE)
        if self._home_pos is not None:
            rect = self.frameGeometry()
            rect.moveTopLeft(self._home_pos)
            area = (QApplication.screenAt(rect.center()) or self.screen()).availableGeometry()
            self.move(keep_inside(rect, area))

    def _on_stats(self, text: str):
        size = self.video.frame_size()
        res = f"{size.width()}×{size.height()} · " if size else ""
        self.info_label.setText(res + text)

    def _on_failed(self, message: str):
        was_live = self.video.frame_size() is not None
        locked = self.client is not None and self.client.end_reason == END_LOCKED
        self._leave_viewer()
        if was_live or locked:  # the connection dropped while casting, not while connecting
            self._show_ended(locked)
            return
        self.failed_text.setText(message)
        self.android.setCurrentWidget(self.failed_page)
        self._show_tab(ANDROID)
        self._set_stage(ANDROID, "error")

    def _on_disconnected(self):
        if self.client is not None:
            self._leave_viewer()
            self._show_ended()

    def _leave_viewer(self):
        self._remember_viewer_place()
        self.disconnect_phone()
        self._restore_home_window()

    def _show_ended(self, locked: bool = False):
        self._devices = []  # the phone may have ended the cast: search again
        self.notice.setText(tr("ended_locked" if locked else "ended"))
        self.notice.show()
        self._refresh_android()
        if not locked:  # how to continue after locking must stay visible until the phone comes back
            QTimer.singleShot(10000, self.notice.hide)

    # ---------- sound and screen ----------
    def _toggle_mute(self):
        audio = self._audio()
        if audio:
            audio.muted = not audio.muted
        self._sync_mute_button()

    def _sync_mute_button(self):
        audio = self._audio()
        muted = bool(audio and audio.muted) or self.volume.value() == 0
        self.mute_btn.set_icon("muted" if muted else "sound")
        self.mute_btn.set_name(tr("unmute") if muted else tr("mute"))

    def _volume_changed(self, value: int):
        self.settings.setValue("volume", value)
        if self.client:
            self.client.audio.volume = value / 100
        if self.airplay.stream is not None:
            self.airplay.stream.audio.volume = value / 100
        self._sync_mute_button()

    def toggle_fullscreen(self):
        if self.stack.currentIndex() != 1:
            return
        if self.isFullScreen():
            self._exit_fullscreen()
        else:
            self.toolbar.hide()
            self.showFullScreen()

    def _exit_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        self.toolbar.show()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_M and self.stack.currentIndex() == 1:
            self._toggle_mute()
        elif event.key() == Qt.Key.Key_I and self.stack.currentIndex() == 1:
            self.info_label.setVisible(self.info_label.isHidden())
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        self._remember_viewer_place()
        self.disconnect_phone(show_page=False)
        self.airplay.stop()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("CCnC")
    app.setWindowIcon(app_icon())
    load_fonts()
    qt_texts = QTranslator(app)  # Qt's own texts: the right-click menu of the address field
    if qt_texts.load(f"qtbase_{i18n.language}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(qt_texts)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
