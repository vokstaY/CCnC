# -*- mode: python -*-
# Сборка CCnC.exe (PyInstaller): pyinstaller --noconfirm pc/ccnc.spec
# Отличие от сборки «по умолчанию» — выкинуты части Qt, которые CCnC не использует
# (Qt Quick/QML, PDF, виртуальная клавиатура, программный OpenGL, переводы Qt).
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

DROP = ("opengl32sw", "qt6quick", "qt6qml", "qt6pdf", "qt6virtualkeyboard", "qt6charts",
        "qt6datavisualization", "qt6multimedia", "qt6webengine", "qt6shadertools",
        "qpdf", "qtvirtualkeyboard", "/translations/", "\\translations\\",
        # PortAudio: нужна только 64-битная версия без ASIO (у ASIO SDK своя лицензия)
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
# Папка, а не один файл: так DLL Qt и FFmpeg (LGPL) можно заменить своими, как требует
# их лицензия, а программа запускается быстрее (не распаковывается каждый раз).
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="CCnC",
    console=False,
    icon="assets/ccnc.ico",
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="CCnC", upx=False)
