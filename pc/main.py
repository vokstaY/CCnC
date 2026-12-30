import sys


def selftest() -> int:
    """Проверка, что в собранном EXE есть декодер H.264, звук и Qt (используется в CI)."""
    try:
        import av
        import sounddevice  # noqa: F401  (подтягивает PortAudio)
        from PySide6.QtWidgets import QApplication, QLabel

        from ccnc import miracast
        if miracast.IS_WINDOWS and miracast.import_error:
            raise RuntimeError(f"Miracast: {miracast.import_error}")

        av.CodecContext.create("h264", "r")
        app = QApplication(["CCnC"])  # проверяет, что платформенный плагин Qt на месте
        label = QLabel("CCnC")
        label.show()
        app.processEvents()
        label.close()
        return 0
    except Exception:
        import traceback

        traceback.print_exc()
        return 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    from ccnc.app import main

    main()
