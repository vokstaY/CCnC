# -*- mode: python -*-
# Сборка CCnC.exe (PyInstaller): pyinstaller --noconfirm pc/ccnc.spec
# Отличие от сборки «по умолчанию» — выкинуты части Qt, которые CCnC не использует
# (Qt Quick/QML, PDF, виртуальная клавиатура, программный OpenGL, переводы Qt).
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

DROP = ("opengl32sw", "qt6quick", "qt6qml", "qt6pdf", "qt6virtualkeyboard", "qt6charts",
        "qt6datavisualization", "qt6multimedia", "qt6webengine", "qt6shadertools",
        "qpdf", "qtvirtualkeyboard", "/translations/", "\\translations\\")


def keep(entry):
    name = entry[0].lower()
    return not any(d in name for d in DROP)


# winrt — пакет без __init__.py, а часть его модулей загружается из C++ по имени,
# поэтому PyInstaller не находит их сам
WINRT = [f"winrt.{m}" for m in (
    "runtime", "runtime._internals", "runtime.interop", "system", "system.hresult",
    "windows.applicationmodel.core", "windows.foundation", "windows.foundation.collections",
    "windows.graphics", "windows.graphics.directx", "windows.graphics.directx.direct3d11",
    "windows.graphics.directx.direct3d11.interop", "windows.media.core", "windows.media.miracast",
    "windows.media.playback", "windows.storage.streams")]

a = Analysis(
    ["main.py"],
    binaries=collect_dynamic_libs("av"),
    hiddenimports=collect_submodules("av") + WINRT,
    excludes=["tkinter", "unittest", "pydoc", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick"],
)
a.binaries = [b for b in a.binaries if keep(b)]
a.datas = [d for d in a.datas if keep(d)]
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="CCnC",
    console=False,
    icon="assets/ccnc.ico",
    upx=False,
)
