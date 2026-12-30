"""Проверка окна ПК на имитации телефона: поиск, показ, конец трансляции, ошибки."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()  # не трогаем настройки пользователя
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pc"))

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from ccnc import airplay  # noqa: E402
from ccnc.app import ANDROID, IPHONE, MainWindow  # noqa: E402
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


def test_ui():
    app = QApplication.instance() or QApplication([])
    load_fonts()
    w = MainWindow()
    w.settings.setValue("last_ip", "127.0.0.1")
    w.show()
    assert w.android.currentWidget() is w.search_page and w.stage.state == "search"

    # подключаться некуда: понятная ошибка без кодов
    w._connect("127.0.0.1", 1)
    assert wait_for(lambda: w.android.currentWidget() is w.failed_page), "нет экрана ошибки"
    assert "Телефон не отвечает" in w.failed_text.text() and w.stage.state == "error"
    w._refresh_android()

    fake = subprocess.Popen([sys.executable, str(ROOT / "tools" / "fake_phone.py"), "2000"])
    try:
        assert wait_for(lambda: w.android.currentWidget() is w.found_page), "телефон не найден"
        assert w.stage.state == "found"
        show = [b for b in w.devices_box.findChildren(QPushButton) if b.text() == "Показать"]
        show[0].click()
        assert wait_for(lambda: w.video.frame_size() is not None), "нет картинки"
        assert w.stack.currentWidget() is w.viewer and w.windowTitle() == "Тестовый телефон"
        assert w.width() < w.height(), "окно не подстроилось под вертикальный экран"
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
        assert "заблокирован" in w.notice.text() and w.notice.isVisible(), w.notice.text()
        if os.environ.get("CCNC_SHOT"):
            w.grab().save(os.environ["CCNC_SHOT"])
    finally:
        fake.kill()

    # сырой журнал uxplay на экран не попадает
    w.airplay.exe = Path("uxplay")
    w._show_tab(IPHONE)
    w.airplay.state = airplay.ERROR
    w._on_airplay_state(airplay.ERROR, "AirPlay остановился (код 1).\nudpsink host=127.0.0.1")
    assert w.iphone.currentWidget() is w.iphone_error and "udpsink" not in w.iphone_error_text.text()
    w._show_tab(ANDROID)
    assert w.stage.state == "search"
    w.close()
    app.processEvents()


if __name__ == "__main__":
    test_ui()
    print("OK")
