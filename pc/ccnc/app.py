"""Окно программы CCnC для ПК."""
import sys
import threading
import time

from PySide6.QtCore import QObject, QPoint, QRect, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QImage, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPushButton, QScrollArea, QSlider, QStackedWidget, QVBoxLayout, QWidget,
)

from . import __version__
from . import airplay, miracast
from .discovery import Device, discover
from .icon import app_icon
from .protocol import STREAM_PORT
from .stream import StreamClient

APP_TITLE = "CCnC — CastCastandCast"

STYLE = """
QWidget { font-size: 14px; }
QMainWindow, #connectPage { background: #15171c; color: #e8e8ea; }
QLabel { color: #e8e8ea; }
QLabel#title { font-size: 30px; font-weight: 700; }
QLabel#subtitle, QLabel#hint { color: #9a9ca5; }
QListWidget { background: #1e2128; border: 1px solid #2b2f38; border-radius: 10px; padding: 6px; color: #e8e8ea; }
QListWidget::item { padding: 12px; border-radius: 8px; }
QListWidget::item:selected { background: #2e6bff; color: white; }
QComboBox { background: #15171c; border: 1px solid #2b2f38; border-radius: 6px; padding: 5px 8px; color: #e8e8ea; }
QLineEdit { background: #1e2128; border: 1px solid #2b2f38; border-radius: 8px; padding: 8px; color: #e8e8ea; }
QPushButton { background: #2b2f38; color: #e8e8ea; border: none; border-radius: 8px; padding: 9px 16px; }
QPushButton:hover { background: #363b46; }
QPushButton#primary { background: #2e6bff; color: white; font-weight: 600; }
QPushButton#primary:hover { background: #4a7fff; }
QPushButton#primary:disabled { background: #2b2f38; color: #6b6e78; }
#toolbar { background: rgba(20, 22, 27, 220); }
#airplayBox { background: #1e2128; border: 1px solid #2b2f38; border-radius: 10px; }
QLabel#airplayTitle { font-weight: 600; }
QPushButton#airplayOn { background: #1f8f4e; color: white; font-weight: 600; }
QPushButton#airplayOn:hover { background: #27a85d; }
QPushButton:disabled { color: #6b6e78; }
"""


class VideoView(QWidget):
    """Рисует последний кадр с сохранением пропорций."""

    double_clicked = Signal()

    def __init__(self):
        super().__init__()
        self._image: QImage | None = None
        self.message = "Подключение…"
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
        p.fillRect(self.rect(), QColor("#000000"))
        if self._image is None:
            p.setPen(QColor("#9a9ca5"))
            p.setFont(QFont(self.font().family(), 13))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)
            return
        size = self._image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        x = (self.width() - size.width()) // 2
        y = (self.height() - size.height()) // 2
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRect(QPoint(x, y), size), self._image)

    def mouseDoubleClickEvent(self, _event):
        self.double_clicked.emit()


class DiscoveryWorker(QObject):
    """Периодически ищет телефоны в фоне."""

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
            finally:
                self._busy = False

        threading.Thread(target=run, daemon=True).start()


class MainWindow(QMainWindow):
    diag_ready = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self._resize_home()
        self.settings = QSettings("CCnC", "CCnC")
        self.client: StreamClient | None = None
        self._resized_for_video = False
        self._landscape = False
        self.wireless = None          # приёмник (AirPlay или Miracast), чья картинка сейчас в окне
        self._wireless_names = {}     # приёмник → имя подключённого устройства

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        scroll = QScrollArea()  # на невысоких экранах страница целиком не помещается
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self._build_connect_page())
        self.stack.addWidget(scroll)
        self.stack.addWidget(self._build_viewer_page())

        self.discovery = DiscoveryWorker()
        self.discovery.found.connect(self._on_devices)
        self.scan_timer = QTimer(self, interval=2500, timeout=self._scan)
        self.scan_timer.start()
        self._scan()

        self.airplay = airplay.AirPlayReceiver()
        self.airplay.state_changed.connect(self._on_airplay_state)
        self.diag_ready.connect(self._on_diag_ready)
        self._fill_networks()
        self._on_airplay_state(airplay.OFF, "")
        self.miracast = miracast.MiracastReceiver()
        self.miracast.state_changed.connect(self._on_miracast_state)
        self.miracast_box.setVisible(miracast.IS_WINDOWS)
        self._on_miracast_state(airplay.OFF, "")
        self.wireless_idle = QTimer(self, interval=500, timeout=self._check_wireless_idle)
        self.wireless_idle.start()
        if self.airplay.available and self.settings.value("airplay_enabled", "false") == "true":
            self.airplay.start()

        fs = QAction(self, shortcut=QKeySequence("F11"), triggered=self.toggle_fullscreen)
        esc = QAction(self, shortcut=QKeySequence("Escape"), triggered=self._exit_fullscreen)
        self.addAction(fs)
        self.addAction(esc)

    def _resize_home(self):
        available = self.screen().availableGeometry().height() - 40  # заголовок окна
        self.resize(500, min(860, available))

    # ---------- страница подключения ----------
    def _build_connect_page(self) -> QWidget:
        page = QWidget(objectName="connectPage")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 28, 28, 28)
        lay.setSpacing(10)

        lay.addWidget(QLabel("CCnC", objectName="title"))
        lay.addWidget(QLabel("CastCastandCast · экран и звук телефона на ПК", objectName="subtitle"))
        lay.addSpacing(14)

        lay.addWidget(QLabel("Android-телефоны"))
        self.device_list = QListWidget()
        self.device_list.itemDoubleClicked.connect(lambda _: self._connect_selected())
        self.device_list.itemSelectionChanged.connect(self._update_connect_button)
        lay.addWidget(self.device_list, 1)

        self.search_label = QLabel("Ищем телефоны в сети…", objectName="hint")
        lay.addWidget(self.search_label)

        self.connect_btn = QPushButton("Подключить", objectName="primary")
        self.connect_btn.setMinimumHeight(44)
        self.connect_btn.clicked.connect(self._connect_selected)
        lay.addWidget(self.connect_btn)

        lay.addSpacing(10)
        lay.addWidget(QLabel("Или введите IP телефона вручную:", objectName="hint"))
        row = QHBoxLayout()
        self.ip_edit = QLineEdit(self.settings.value("last_ip", ""))
        self.ip_edit.setPlaceholderText("например, 192.168.1.23")
        self.ip_edit.returnPressed.connect(self._connect_manual)
        manual_btn = QPushButton("Подключить по IP")
        manual_btn.clicked.connect(self._connect_manual)
        row.addWidget(self.ip_edit, 1)
        row.addWidget(manual_btn)
        lay.addLayout(row)

        hint = QLabel(
            "1. На телефоне откройте CCnC и нажмите «Начать трансляцию».\n"
            "2. Телефон появится в списке выше.\n"
            "По кабелю: включите на телефоне «USB-модем».",
            objectName="hint",
        )
        hint.setWordWrap(True)
        lay.addSpacing(6)
        lay.addWidget(hint)
        lay.addSpacing(8)
        lay.addWidget(self._build_miracast_box())
        lay.addWidget(self._build_airplay_box())
        lay.addWidget(QLabel(f"v{__version__}", objectName="hint"), 0, Qt.AlignmentFlag.AlignRight)
        self._update_connect_button()
        return page

    def _build_airplay_box(self) -> QWidget:
        box = QWidget(objectName="airplayBox")
        box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        v = QVBoxLayout(box)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(6)
        row = QHBoxLayout()
        row.addWidget(QLabel("iPhone / iPad (AirPlay)", objectName="airplayTitle"), 1)
        self.airplay_btn = QPushButton("Включить")
        self.airplay_btn.setMinimumWidth(120)
        self.airplay_btn.clicked.connect(self._toggle_airplay)
        row.addWidget(self.airplay_btn)
        v.addLayout(row)
        self.airplay_label = QLabel("", objectName="hint")
        self.airplay_label.setWordWrap(True)
        self.airplay_label.setMinimumHeight(self.airplay_label.fontMetrics().lineSpacing() * 3 + 4)
        v.addWidget(self.airplay_label)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Сеть:", objectName="hint"))
        self.network_combo = QComboBox()
        self.network_combo.setToolTip("В какой сети объявлять ПК для iPhone. Выберите Wi-Fi/Ethernet, где iPhone, а не VPN.")
        self.network_combo.activated.connect(self._network_changed)
        row2.addWidget(self.network_combo, 1)
        self.log_btn = QPushButton("Журнал")
        self.log_btn.setToolTip("Скопировать журнал AirPlay для отправки разработчику")
        self.log_btn.clicked.connect(self._copy_airplay_log)
        row2.addWidget(self.log_btn)
        v.addLayout(row2)
        return box

    def _build_miracast_box(self) -> QWidget:
        box = QWidget(objectName="airplayBox")
        box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        v = QVBoxLayout(box)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(6)
        row = QHBoxLayout()
        row.addWidget(QLabel("Android без приложения", objectName="airplayTitle"), 1)
        log_btn = QPushButton("Журнал")
        log_btn.setToolTip("Скопировать журнал Miracast для отправки разработчику")
        log_btn.clicked.connect(self._copy_miracast_log)
        row.addWidget(log_btn)
        self.miracast_btn = QPushButton("Включить")
        self.miracast_btn.setMinimumWidth(120)
        self.miracast_btn.clicked.connect(self._toggle_miracast)
        row.addWidget(self.miracast_btn)
        v.addLayout(row)
        self.miracast_label = QLabel("", objectName="hint")
        self.miracast_label.setWordWrap(True)
        self.miracast_label.setMinimumHeight(self.miracast_label.fontMetrics().lineSpacing() * 3 + 4)
        v.addWidget(self.miracast_label)
        self.miracast_box = box
        return box

    def _copy_miracast_log(self):
        QApplication.clipboard().setText(self.miracast.diagnostics())
        QMessageBox.information(self, "CCnC", "Журнал Miracast скопирован. Вставьте его в сообщение (Ctrl+V).")

    def _toggle_miracast(self):
        if self.miracast.running:
            self.miracast.stop()
        else:
            self.miracast.start()

    def _on_miracast_state(self, state: str, detail: str):
        if state == airplay.STARTING:
            self._attach_stream(self.miracast)
        elif state == airplay.CONNECTED:
            if self.client is not None or self.wireless is not None:
                self.miracast.restart()  # окно занято другим устройством
                return
            self._set_wireless_name(self.miracast, detail)
        on = state in (airplay.STARTING, airplay.READY, airplay.CONNECTED)
        self._style_toggle(self.miracast_btn, on, self.miracast.available)
        if not self.miracast.available:
            text = "Недоступно: нужны Windows 10 (1903) или новее и модуль Miracast."
        elif state == airplay.STARTING:
            text = "Запускаем приём Miracast…"
        elif state == airplay.READY:
            text = (f"Ждём телефон: Screencast / Smart View / «Беспроводной дисплей» → «{self.miracast.name}». "
                    "Wi-Fi на телефоне и ПК должен быть включён.")
        elif state == airplay.CONNECTED:
            text = f"Подключён: {detail}. Ждём картинку…"
        elif state == airplay.ERROR:
            text = detail or "Ошибка Miracast."
        else:
            text = ("Встроенная в телефон трансляция экрана (Miracast). Есть не у всех: "
                    "Google Pixel, например, её не поддерживает.")
        self.miracast_label.setText(text)

    @staticmethod
    def _style_toggle(btn: QPushButton, on: bool, available: bool):
        btn.setText("Выключить" if on else "Включить")
        btn.setObjectName("airplayOn" if on else "")
        btn.style().unpolish(btn)
        btn.style().polish(btn)
        btn.setEnabled(available)

    def _fill_networks(self):
        saved = self.settings.value("airplay_ip", "")
        nets = airplay.lan_interfaces()
        self.network_combo.clear()
        for ip, name in nets:
            self.network_combo.addItem(f"{name} — {ip}", ip)
        if saved and saved not in [ip for ip, _ in nets]:
            self.network_combo.addItem(f"{saved} (нет сейчас)", saved)
        idx = self.network_combo.findData(saved) if saved else 0
        self.network_combo.setCurrentIndex(max(idx, 0))
        self.airplay.ip = self.network_combo.currentData() or ""

    def _network_changed(self, _index: int):
        ip = self.network_combo.currentData() or ""
        self.settings.setValue("airplay_ip", ip)
        if ip != self.airplay.ip:
            self.airplay.ip = ip
            if self.airplay.running:
                self.airplay.stop()
                self.airplay.start()

    def _copy_airplay_log(self):
        self.log_btn.setEnabled(False)
        self.log_btn.setText("Собираем…")
        threading.Thread(target=lambda: self.diag_ready.emit(self.airplay.diagnostics()), daemon=True).start()

    def _on_diag_ready(self, text: str):
        QApplication.clipboard().setText(text)
        self.log_btn.setEnabled(True)
        self.log_btn.setText("Журнал")
        QMessageBox.information(self, "CCnC", "Журнал AirPlay скопирован. Вставьте его в сообщение (Ctrl+V).")

    def _toggle_airplay(self):
        if self.airplay.running:
            self.airplay.stop()
            self.settings.setValue("airplay_enabled", "false")
        else:
            self.settings.setValue("airplay_enabled", "true")
            self._fill_networks()
            self.airplay.start()

    def _on_airplay_state(self, state: str, detail: str):
        name = self.airplay.name
        if state == airplay.STARTING:
            self._attach_stream(self.airplay)
        if state == airplay.CONNECTED:
            self._set_wireless_name(self.airplay, detail or "iPhone")
        on = state in (airplay.STARTING, airplay.READY, airplay.CONNECTED)
        self._style_toggle(self.airplay_btn, on, self.airplay.available)
        if not self.airplay.available:
            text = ("Модуль AirPlay не найден. Скачайте сборку CCnC целиком "
                    "(рядом с CCnC.exe должна лежать папка uxplay).")
        elif state == airplay.STARTING:
            text = "Запускаем приём AirPlay…"
        elif state == airplay.READY:
            ip = f" (сеть {self.airplay.announced_ip})" if self.airplay.announced_ip else ""
            text = (f"Ждём iPhone{ip}: Пункт управления → «Повтор экрана» → «{name}». "
                    "Картинка и звук появятся в этом окне.")
        elif state == airplay.CONNECTED:
            text = f"Подключён: {detail}."
        elif state == airplay.ERROR:
            text = detail or "Ошибка AirPlay."
        else:
            text = ("Транслируйте экран iPhone или iPad без приложений: включите приём, "
                    "и ПК появится в «Повторе экрана».")
        self.airplay_label.setText(text)

    def _scan(self):
        if self.stack.currentIndex() != 0:
            return
        last = self.settings.value("last_ip", "")
        self.discovery.scan([last] if last else [])

    def _on_devices(self, devices: list[Device]):
        selected = self._selected_device()
        self.device_list.clear()
        for d in devices:
            text = f"📱  {d.name}\n      {d.host}" + ("   · занят другим ПК" if d.busy else "")
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, d)
            self.device_list.addItem(item)
            if selected and selected.host == d.host:
                item.setSelected(True)
        if devices and not self.device_list.selectedItems():
            self.device_list.item(0).setSelected(True)
        self.search_label.setText(
            f"Найдено: {len(devices)}" if devices else
            "Телефоны не найдены. Проверьте, что трансляция на телефоне запущена и вы в одной сети."
        )
        self._update_connect_button()

    def _selected_device(self) -> Device | None:
        items = self.device_list.selectedItems()
        return items[0].data(Qt.ItemDataRole.UserRole) if items else None

    def _update_connect_button(self):
        self.connect_btn.setEnabled(self._selected_device() is not None)

    def _connect_selected(self):
        d = self._selected_device()
        if d:
            self._connect(d.host, d.port)

    def _connect_manual(self):
        text = self.ip_edit.text().strip()
        if not text:
            return
        host, _, port = text.partition(":")
        self._connect(host, int(port) if port.isdigit() else STREAM_PORT)

    # ---------- страница просмотра ----------
    def _build_viewer_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.video = VideoView()
        self.video.double_clicked.connect(self.toggle_fullscreen)
        lay.addWidget(self.video, 1)

        self.toolbar = QWidget(objectName="toolbar")
        bar = QHBoxLayout(self.toolbar)
        bar.setContentsMargins(10, 6, 10, 6)
        self.disconnect_btn = QPushButton("Отключить")
        self.disconnect_btn.clicked.connect(self._disconnect_clicked)
        self.fullscreen_btn = QPushButton("Во весь экран")
        self.fullscreen_btn.clicked.connect(self.toggle_fullscreen)
        self.mute_btn = QPushButton("🔊")
        self.mute_btn.setFixedWidth(44)
        self.mute_btn.clicked.connect(self._toggle_mute)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(int(self.settings.value("volume", 100)))
        self.volume.setFixedWidth(110)
        self.volume.valueChanged.connect(self._volume_changed)
        self.info_label = QLabel("")
        self.info_label.setStyleSheet("color:#9a9ca5;")

        bar.addWidget(self.disconnect_btn)
        bar.addWidget(self.fullscreen_btn)
        bar.addSpacing(8)
        bar.addWidget(self.mute_btn)
        bar.addWidget(self.volume)
        bar.addStretch(1)
        bar.addWidget(self.info_label)
        lay.addWidget(self.toolbar)
        return page

    # ---------- AirPlay и Miracast в окне просмотра ----------
    def _attach_stream(self, receiver):
        """Подключает новый поток приёмника (создаётся при каждом включении) к окну."""
        stream = receiver.stream
        if stream is None:
            return
        # Слоты — методы окна, а не лямбды: кадры приходят из чужих потоков, и только так
        # Qt переносит их обработку в главный поток.
        if receiver is self.airplay:
            stream.frame_ready.connect(self._on_airplay_frame)
            stream.stats.connect(self._on_airplay_stats)
        else:
            stream.frame_ready.connect(self._on_miracast_frame)
            stream.stats.connect(self._on_miracast_stats)
        stream.audio.volume = self.volume.value() / 100

    def _set_wireless_name(self, receiver, name: str):
        self._wireless_names[receiver] = name
        if self.wireless is receiver:
            self.setWindowTitle(f"{name} — CCnC")

    def _on_airplay_frame(self, img: QImage):
        self._on_wireless_frame(self.airplay, img)

    def _on_miracast_frame(self, img: QImage):
        self._on_wireless_frame(self.miracast, img)

    def _on_airplay_stats(self, text: str):
        if self.wireless is self.airplay:
            self._on_stats(text)

    def _on_miracast_stats(self, text: str):
        if self.wireless is self.miracast:
            self._on_stats(text)

    def _on_wireless_frame(self, receiver, img: QImage):
        stream = receiver.stream
        if self.client is not None or stream is None or self.wireless not in (None, receiver):
            return  # окно занято другим устройством или приём уже выключен
        if self.wireless is None:
            self.wireless = receiver
            self._resized_for_video = False
            self.setWindowTitle(f"{self._wireless_names.get(receiver, 'Телефон')} — CCnC")
            self.info_label.setText("")
            err = stream.audio.error
            self.mute_btn.setEnabled(err is None)
            self.volume.setEnabled(err is None)
            if err:
                self.mute_btn.setText("🔇")
                self.mute_btn.setToolTip(err)
            else:
                self._sync_mute_button()
            self.stack.setCurrentIndex(1)
        self._on_frame(img)

    def _check_wireless_idle(self):
        """Телефон закончил трансляцию — возвращаемся на главный экран."""
        if self.wireless is None:
            return
        stream = self.wireless.stream
        idle = stream is None or time.monotonic() - stream.last_frame_time > 1.5
        if idle and self.wireless.state != airplay.CONNECTED:
            self._leave_wireless_view()

    def _leave_wireless_view(self):
        self.wireless = None
        self._exit_fullscreen()
        self.stack.setCurrentIndex(0)
        self.setWindowTitle(APP_TITLE)
        self._resize_home()
        self._scan()

    def _disconnect_clicked(self):
        receiver = self.wireless
        if receiver is not None:
            self._leave_wireless_view()
            receiver.restart()  # разрывает соединение с устройством
        else:
            self.disconnect_phone()

    def _audio(self):
        if self.client is not None:
            return self.client.audio
        if self.wireless is not None and self.wireless.stream is not None:
            return self.wireless.stream.audio
        return None

    # ---------- подключение ----------
    def _connect(self, host: str, port: int):
        self.wireless = None
        self.disconnect_phone(show_page=False)
        self.settings.setValue("last_ip", host)
        self.ip_edit.setText(host)
        self._resized_for_video = False
        self.video.clear(f"Подключаемся к {host}…")
        self.info_label.setText("")
        self.stack.setCurrentIndex(1)

        c = StreamClient(host, port)
        c.audio.volume = self.volume.value() / 100
        c.connected.connect(self._on_connected)
        c.frame_ready.connect(self._on_frame)
        c.stats.connect(self._on_stats)
        c.failed.connect(self._on_failed)
        c.disconnected.connect(self._on_disconnected)
        self.client = c
        c.start()

    def disconnect_phone(self, show_page: bool = True):
        if self.client is not None:
            c = self.client
            self.client = None
            for sig in (c.connected, c.frame_ready, c.stats, c.failed, c.disconnected):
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
        self.setWindowTitle(f"{name} — CCnC")
        self.video.clear(f"Подключено к «{name}». Ждём картинку…")
        self.mute_btn.setEnabled(has_audio)
        self.volume.setEnabled(has_audio)
        if not has_audio:
            self.mute_btn.setText("🔇")
            reason = self.client.audio.error if self.client else None
            self.mute_btn.setToolTip(reason or "Звук выключен на телефоне")
        else:
            self._sync_mute_button()

    def _on_frame(self, img: QImage):
        self.video.set_image(img)
        landscape = img.width() > img.height()
        changed = not self._resized_for_video or landscape != self._landscape
        if changed and not self.isFullScreen() and not self.isMaximized():
            # подгоняем окно под картинку при первом кадре и при повороте телефона
            self._resized_for_video = True
            self._landscape = landscape
            self._fit_window_to(img.width(), img.height())

    def _fit_window_to(self, w: int, h: int):
        screen = self.screen().availableGeometry()
        max_w, max_h = int(screen.width() * 0.9), int(screen.height() * 0.85)
        scale = min(max_w / w, max_h / h, 1.0)
        self.resize(max(320, int(w * scale)), max(240, int(h * scale) + self.toolbar.sizeHint().height()))

    def _on_stats(self, text: str):
        size = self.video.frame_size()
        res = f"{size.width()}×{size.height()} · " if size else ""
        self.info_label.setText(res + text)

    def _on_failed(self, message: str):
        self.disconnect_phone()
        self.setWindowTitle(APP_TITLE)
        self._resize_home()
        QMessageBox.warning(self, "CCnC", message)

    def _on_disconnected(self):
        if self.client is None:
            return
        self.disconnect_phone()
        self.setWindowTitle(APP_TITLE)
        self._resize_home()
        self.search_label.setText("Трансляция завершена.")

    # ---------- звук и экран ----------
    def _toggle_mute(self):
        audio = self._audio()
        if audio:
            audio.muted = not audio.muted
        self._sync_mute_button()

    def _sync_mute_button(self):
        audio = self._audio()
        muted = bool(audio and audio.muted) or self.volume.value() == 0
        self.mute_btn.setText("🔇" if muted else "🔊")
        self.mute_btn.setToolTip("Включить звук" if muted else "Выключить звук")

    def _volume_changed(self, value: int):
        self.settings.setValue("volume", value)
        if self.client:
            self.client.audio.volume = value / 100
        for receiver in (self.airplay, self.miracast):
            if receiver.stream is not None:
                receiver.stream.audio.volume = value / 100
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
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        self.disconnect_phone(show_page=False)
        self.airplay.stop()
        self.miracast.stop(wait=5)  # дождаться, пока Windows выключит приёмник
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("CCnC")
    app.setWindowIcon(app_icon())
    app.setStyleSheet(STYLE)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
