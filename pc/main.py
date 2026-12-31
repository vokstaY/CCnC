import sys

# One 64x64 H.264 keyframe of colour (45, 106, 254) to check the decoder.
SELFTEST_H264 = (
    "AAAAAWdkAAqsTCIhNCAAAAMAIAAAB5HiRMIwAAAAAWjoQw8siwAAAAFliIICX/7oyfzLJXd3UW8qZfSy9pxzCPR0"
    "j/rkHZkvIIcFZB4uJw=="
)


def selftest() -> int:
    """Checks that the built EXE has the H.264 decoder, sound and Qt (used in CI)."""
    try:
        import base64
        import ssl

        import av
        import sounddevice  # noqa: F401  (loads PortAudio)
        from PySide6.QtWidgets import QApplication, QLabel

        if not ssl.HAS_TLSv1_3:
            raise RuntimeError("no TLS 1.3")
        ctx = av.CodecContext.create("h264", "r")
        frames = ctx.decode(av.Packet(base64.b64decode(SELFTEST_H264))) + ctx.decode(None)
        red, green, blue = frames[0].to_ndarray(format="rgb24")[5, 5]
        if not (red < 80 and 80 < green < 130 and blue > 220):
            raise RuntimeError(f"wrong frame colour: {red}, {green}, {blue}")
        av.CodecContext.create("opus", "r")
        app = QApplication(["CCnC"])  # checks that the Qt platform plugin is in place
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
