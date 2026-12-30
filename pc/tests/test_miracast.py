"""Проверка приёма Miracast без телефона (только Windows).

1. MediaPlayer → Direct3D → QImage: проигрываем сгенерированный ролик тем же PlayerStream,
   через который идёт картинка с телефона, и сверяем цвета.
2. Приёмник запускается и останавливается без зависаний. На серверах CI нет Wi-Fi, поэтому
   там правильный итог — понятная ошибка, а не «Ждём телефон».
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

if sys.platform != "win32":
    print("SKIP: только Windows")
    sys.exit(0)

import av  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ccnc import airplay, miracast  # noqa: E402

W, H = 640, 360


def make_clip(path: Path):
    """Левая половина красная, правая синяя."""
    rgb = np.zeros((H, W, 3), np.uint8)
    rgb[:, : W // 2, 0] = 255
    rgb[:, W // 2:, 2] = 255
    with av.open(str(path), "w") as out:
        st = out.add_stream("libx264", rate=30)
        st.width, st.height, st.pix_fmt = W, H, "yuv420p"
        for _ in range(90):
            out.mux(st.encode(av.VideoFrame.from_ndarray(rgb, format="rgb24")))
        out.mux(st.encode(None))


def wait(app, cond, timeout: float) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_player(app):
    from winrt.windows.foundation import Uri
    from winrt.windows.media.core import MediaSource

    clip = Path(tempfile.mkdtemp()) / "clip.mp4"
    make_clip(clip)
    frames, log = [], []
    stream = miracast.PlayerStream(log.append)
    stream.audio.volume = 0.5
    stream.frame_ready.connect(frames.append)
    stream.open(MediaSource.create_from_uri(Uri(clip.as_uri())))
    ok = wait(app, lambda: len(frames) >= 10, 20)
    stream.close()
    print("кадров:", len(frames), "журнал:", log)
    assert ok, "кадры не пришли"
    img = frames[-1]
    left, right = img.pixelColor(W // 4, H // 2), img.pixelColor(W * 3 // 4, H // 2)
    print("размер", img.width(), img.height(), "слева", left.getRgb(), "справа", right.getRgb())
    assert (img.width(), img.height()) == (W, H)
    assert left.red() > 200 and left.blue() < 60, "слева должен быть красный"
    assert right.blue() > 200 and right.red() < 60, "справа должен быть синий"


def test_receiver(app):
    states = []
    r = miracast.MiracastReceiver()
    r.state_changed.connect(lambda s, d: states.append((s, d)))
    r.start()
    finished = wait(app, lambda: r.state in (airplay.READY, airplay.ERROR), 60)
    print(r.diagnostics())
    print("состояния:", states)
    assert finished, "приёмник завис при запуске"
    r.stop(wait=15)
    assert not r._thread.is_alive(), "поток приёмника не завершился"


if __name__ == "__main__":
    assert miracast.import_error is None, miracast.import_error
    app = QApplication([])
    test_player(app)
    test_receiver(app)
    print("OK")
