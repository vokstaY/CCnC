import sys


def selftest() -> int:
    """Проверка, что в собранном EXE есть декодер H.264, звук и Qt (используется в CI)."""
    try:
        import av
        import sounddevice  # noqa: F401  (подтягивает PortAudio)
        from PySide6.QtGui import QImage  # noqa: F401

        av.CodecContext.create("h264", "r")
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    from ccnc.app import main

    main()
