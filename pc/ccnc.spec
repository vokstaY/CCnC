# -*- mode: python -*-
# Builds CCnC.exe (PyInstaller): pyinstaller --noconfirm pc/ccnc.spec
# Unlike a default build, it leaves out the parts of Qt that CCnC does not use
# (Qt Quick/QML, PDF, virtual keyboard, software OpenGL, Qt translations).
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

DROP = ("opengl32sw", "qt6quick", "qt6qml", "qt6pdf", "qt6virtualkeyboard", "qt6charts",
        "qt6datavisualization", "qt6multimedia", "qt6webengine", "qt6shadertools",
        "qpdf", "qtvirtualkeyboard", "/translations/", "\\translations\\",
        # PortAudio: only the 64-bit version without ASIO is needed (the ASIO SDK has its own licence)
        "-asio.dll", "libportaudio32bit", "libportaudioarm64")


def keep(entry):
    name = entry[0].lower()
    if name.endswith(("qtbase_ru.qm", "qtbase_es.qm")):  # Qt's own texts for our languages
        return True
    return not any(d in name for d in DROP)


a = Analysis(
    ["main.py"],
    binaries=collect_dynamic_libs("av"),
    datas=[("ccnc/fonts", "ccnc/fonts")],
    hiddenimports=collect_submodules("av"),
    excludes=["tkinter", "unittest", "pydoc", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick"],
)
a.binaries = [b for b in a.binaries if keep(b)]
a.datas = [d for d in a.datas if keep(d)]
pyz = PYZ(a.pure)
# A folder rather than a single file: this way the Qt and FFmpeg DLLs (LGPL) can be replaced, as their
# licence requires, and the program starts faster (nothing to unpack every time).
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="CCnC",
    console=False,
    icon="assets/ccnc.ico",
    manifest="ccnc.manifest",  # sharp on every screen: the Store checks for DPI awareness
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="CCnC", upx=False)
