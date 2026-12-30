"""Проверка окна ПК на имитации телефона: поиск, показ, конец трансляции, ошибки."""
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()  # не трогаем настройки пользователя
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pc"))

from PySide6.QtCore import QPoint, QRect, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from ccnc import airplay, i18n  # noqa: E402
from ccnc.discovery import Device  # noqa: E402
from ccnc.app import ANDROID, HOME_SIZE, IPHONE, MainWindow, keep_inside  # noqa: E402
from ccnc.i18n import tr  # noqa: E402
from ccnc.protocol import STREAM_PORT  # noqa: E402
from ccnc.ui import load_fonts  # noqa: E402

QSettings.setDefaultFormat(QSettings.Format.IniFormat)


def wait_for(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def on_screen(w) -> bool:
    return w.screen().availableGeometry().contains(w.frameGeometry())


def check_narrow(w):
    """Ни в одном размере окна кнопки не обрезаны по ширине."""
    w.scan_timer.stop()
    w._on_devices([Device("Очень длинное имя телефона", "10.0.0.2", 1, True), Device("Pixel", "10.0.0.3", 1, False)])
    exe, w.airplay.exe = w.airplay.exe, Path("uxplay")
    for tab, pages in ((ANDROID, w.android), (IPHONE, w.iphone)):
        w._show_tab(tab)
        for i in range(pages.count()):
            pages.setCurrentIndex(i)
            for width in (1, 560, 640, 700, 880):
                w.resize(width, 1 if width == 1 else 600)
                QApplication.processEvents()
                view = pages.currentWidget().viewport()
                for b in view.findChildren(QPushButton):
                    left = b.mapTo(view, QPoint(0, 0)).x()
                    assert left >= 0 and left + b.width() <= view.width(), (tab, i, width, b.text())
                    assert b.width() >= b.minimumSizeHint().width(), (tab, i, width, b.text())
    w.airplay.exe = exe
    w._show_tab(ANDROID)
    w._on_devices([])
    w._on_devices([])
    w._refresh_android()
    w.resize(*HOME_SIZE)
    w.scan_timer.start()


def test_keep_inside():
    area = QRect(0, 0, 1000, 700)
    assert keep_inside(QRect(-50, 300, 400, 600), area) == QPoint(0, 100)
    assert keep_inside(QRect(800, 10, 400, 600), area) == QPoint(600, 10)
    assert keep_inside(QRect(10, 10, 1200, 900), area) == QPoint(0, 0)


def test_texts():
    """Every text exists in all languages with the same placeholders and line breaks."""
    for key, texts in i18n.TEXTS.items():
        assert len(texts) == len(i18n.LANGUAGES) and all(texts), key
        assert len({tuple(sorted(re.findall(r"{(\w+)", t))) for t in texts}) == 1, key
        assert len({t.count("\n") for t in texts}) == 1, key
    assert i18n.pick(["ru-RU", "en-US"]) == "ru"
    assert i18n.pick(["es-419", "es"]) == "es"
    assert i18n.pick(["nb-NO", "nb"]) == "en"
    assert i18n.pick(["nb-NO", "nb", "ru-RU"]) == "ru"
    assert i18n.pick([]) == "en"


def test_layout_in_all_languages():
    _app = QApplication.instance() or QApplication([])
    load_fonts()
    system = i18n.language
    for code in i18n.LANGUAGES:
        i18n.set_language(code)
        w = MainWindow()
        w.show()
        check_narrow(w)
        w.close()
    i18n.set_language(system)


def test_ui():
    app = QApplication.instance() or QApplication([])
    load_fonts()
    w = MainWindow()
    w.settings.setValue("last_ip", "127.0.0.1")
    w.show()
    assert w.android.currentWidget() is w.search_page and w.stage.state == "search"
    check_narrow(w)

    # подключаться некуда: понятная ошибка без кодов
    w._connect("127.0.0.1", 1)
    assert wait_for(lambda: w.android.currentWidget() is w.failed_page), "нет экрана ошибки"
    assert w.failed_text.text() == tr("err_no_answer") and w.stage.state == "error"
    w._refresh_android()

    fake = subprocess.Popen([sys.executable, str(ROOT / "tools" / "fake_phone.py"), "2000"])
    try:
        assert wait_for(lambda: w.android.currentWidget() is w.found_page), "телефон не найден"
        assert w.stage.state == "found"
        show = [b for b in w.devices_box.findChildren(QPushButton) if b.text() == tr("show") and b.isVisible()]
        home = w.pos()
        show[0].click()
        assert wait_for(lambda: w.video.frame_size() is not None), "нет картинки"
        assert w.stack.currentWidget() is w.viewer and w.windowTitle() == "Тестовый телефон"
        assert w.width() < w.height(), "окно не подстроилось под вертикальный экран"
        assert on_screen(w), (w.frameGeometry(), w.screen().availableGeometry())

        # окно передвинули: в следующий раз показ откроется там же, главный экран остаётся на своём месте
        w.move(w.screen().availableGeometry().topLeft())
        QApplication.processEvents()
        place = w.frameGeometry()
        w._disconnect_clicked()
        assert w.pos() == home, (w.pos(), home)
        assert wait_for(lambda: w.android.currentWidget() is w.found_page), "телефон не найден снова"
        w._connect("127.0.0.1", 27183)
        assert wait_for(lambda: w.video.frame_size() is not None), "нет картинки во второй раз"
        assert (w.frameGeometry().center() - place.center()).manhattanLength() <= 2, (w.frameGeometry(), place)
        assert on_screen(w)
        w._toggle_mute()
        assert w.mute_btn.icon_name == "muted" or not w.mute_btn.isEnabled()
    finally:
        fake.kill()
    assert wait_for(lambda: w.stack.currentWidget() is w.home), "не вернулись на главный экран"
    assert w.android.currentWidget() is w.search_page and w.notice.isVisible()

    # телефон заблокировали: объясняем причину и не убираем подсказку сами
    env = {**os.environ, "CCNC_FAKE_LOCK": "1"}
    fake = subprocess.Popen([sys.executable, str(ROOT / "tools" / "fake_phone.py"), "60"], env=env)
    try:
        assert wait_for(lambda: w.android.currentWidget() is w.found_page), "телефон не найден"
        w._connect("127.0.0.1", STREAM_PORT)
        assert wait_for(lambda: w.video.frame_size() is not None), "нет картинки"
        assert wait_for(lambda: w.stack.currentWidget() is w.home), "не вернулись на главный экран"
        assert w.notice.text() == tr("ended_locked") and w.notice.isVisible(), w.notice.text()
        if os.environ.get("CCNC_SHOT"):
            w.grab().save(os.environ["CCNC_SHOT"])
    finally:
        fake.kill()

    # сырой журнал uxplay на экран не попадает
    w.airplay.exe = Path("uxplay")
    w._show_tab(IPHONE)
    w.airplay.state = airplay.ERROR
    w._on_airplay_state(airplay.ERROR, "AirPlay stopped (code 1).\nudpsink host=127.0.0.1")
    assert w.iphone.currentWidget() is w.iphone_error and "udpsink" not in w.iphone_error_text.text()
    w._show_tab(ANDROID)
    assert w.stage.state == "search"
    w.close()
    app.processEvents()


if __name__ == "__main__":
    test_keep_inside()
    test_texts()
    test_layout_in_all_languages()
    test_ui()
    print("OK")
