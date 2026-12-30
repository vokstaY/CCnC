"""Складывает лицензии всего, что попало в CCnC.exe, в папку для пользователя.

python pc/collect_licenses.py <папка-назначения> [папка сборки FFmpeg]
"""
import shutil
import sys
from importlib.metadata import distribution
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGES = ["PySide6_Essentials", "shiboken6", "av", "numpy", "sounddevice", "cffi", "psutil", "pyinstaller"]
NOTES = {
    "PySide6_Essentials": "Qt и PySide6 используются по LGPL-3.0. Исходники: https://download.qt.io/official_releases/ "
                          "и https://code.qt.io/cgit/pyside/pyside-setup.git. Сторонний код внутри Qt: "
                          "https://doc.qt.io/qt-6/licenses-used-in-qt.html",
    "sounddevice": "Включает PortAudio (MIT): https://www.portaudio.com/license.html",
    "pyinstaller": "Только загрузчик; его исключение из GPL разрешает распространять собранные программы.",
}


def is_license(path) -> bool:
    name = path.name.lower()
    return ".dist-info" in str(path) and ("licenses" in path.parts or name.startswith(("license", "copying", "authors")))


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE.parent / "LICENSE", out / "CCnC-LICENSE.txt")
    lines = [
        "CCnC: GPL-3.0 (CCnC-LICENSE.txt), исходный код: https://github.com/vokstaY/CCnC", "",
        "Сторонние компоненты CCnC для Windows", "=" * 38, "",
    ]
    for name in PACKAGES:
        dist = distribution(name)
        meta = dist.metadata
        lines.append(f"{name} {dist.version}: {meta.get('License-Expression') or meta.get('License') or 'см. файлы'}")
        if name in NOTES:
            lines.append(f"    {NOTES[name]}")
        for f in filter(is_license, dist.files or []):
            # у numpy несколько файлов LICENSE в разных папках, поэтому сохраняем вложенность
            inner = f.parts[f.parts.index("licenses") + 1:] if "licenses" in f.parts else (f.name,)
            target = (out / name).joinpath(*inner)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(dist.locate_file(f), target)
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.is_file():
        shutil.copy(python_license, out / "Python-LICENSE.txt")
    lines.append(f"Python {sys.version.split()[0]}: PSF-2.0 (Python-LICENSE.txt, там же OpenSSL, libffi и др.)")
    if len(sys.argv) > 2:
        ffmpeg = Path(sys.argv[2])
        shutil.copy(ffmpeg / "LICENSE.txt", out / "FFmpeg-LGPL-2.1.txt")
        shutil.copy(ffmpeg / "SOURCE.txt", out / "FFmpeg-SOURCE.txt")
        lines.append("FFmpeg: LGPL-2.1-or-later (FFmpeg-SOURCE.txt)")
    for text in (HERE / "licenses").glob("*.txt"):
        shutil.copy(text, out / text.name)
    lines += [
        "",
        "Библиотеки под LGPL лежат отдельными DLL в папке _internal: их можно заменить своими сборками.",
        "Модуль AirPlay (папка uxplay, если она есть) — отдельная программа под GPL-3.0, см. uxplay/README.txt.",
    ]
    (out / "THIRD-PARTY.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
