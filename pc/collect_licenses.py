"""Collects the licences of everything bundled into CCnC.exe into a folder for the user.

python pc/collect_licenses.py <output-folder> [FFmpeg build folder]
"""
import shutil
import sys
from importlib.metadata import distribution
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGES = ["PySide6_Essentials", "shiboken6", "av", "numpy", "sounddevice", "cffi", "psutil", "pyinstaller"]
NOTES = {
    "PySide6_Essentials": "Qt and PySide6 are used under LGPL-3.0. Sources: https://download.qt.io/official_releases/ "
                          "and https://code.qt.io/cgit/pyside/pyside-setup.git. Third-party code inside Qt: "
                          "https://doc.qt.io/qt-6/licenses-used-in-qt.html",
    "sounddevice": "Includes PortAudio (MIT): https://www.portaudio.com/license.html",
    "pyinstaller": "Only the bootloader; its GPL exception allows distributing the programs built with it.",
}


def is_license(path) -> bool:
    name = path.name.lower()
    return ".dist-info" in str(path) and ("licenses" in path.parts or name.startswith(("license", "copying", "authors")))


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE.parent / "LICENSE", out / "CCnC-LICENSE.txt")
    lines = [
        "CCnC: GPL-3.0 (CCnC-LICENSE.txt), source code: https://github.com/vokstaY/CCnC", "",
        "Third-party components of CCnC for Windows", "=" * 42, "",
    ]
    for name in PACKAGES:
        dist = distribution(name)
        meta = dist.metadata
        lines.append(f"{name} {dist.version}: {meta.get('License-Expression') or meta.get('License') or 'see files'}")
        if name in NOTES:
            lines.append(f"    {NOTES[name]}")
        for f in filter(is_license, dist.files or []):
            # numpy has several LICENSE files in different folders, so keep the nesting
            inner = f.parts[f.parts.index("licenses") + 1:] if "licenses" in f.parts else (f.name,)
            target = (out / name).joinpath(*inner)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(dist.locate_file(f), target)
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.is_file():
        shutil.copy(python_license, out / "Python-LICENSE.txt")
    lines.append(f"Python {sys.version.split()[0]}: PSF-2.0 (Python-LICENSE.txt, also covers OpenSSL, libffi and others)")
    if len(sys.argv) > 2:
        ffmpeg = Path(sys.argv[2])
        shutil.copy(ffmpeg / "LICENSE.txt", out / "FFmpeg-LGPL-2.1.txt")
        shutil.copy(ffmpeg / "SOURCE.txt", out / "FFmpeg-SOURCE.txt")
        lines.append("FFmpeg: LGPL-2.1-or-later (FFmpeg-SOURCE.txt)")
    for text in (HERE / "licenses").glob("*.txt"):
        shutil.copy(text, out / text.name)
    lines += [
        "",
        "LGPL libraries are separate DLLs in the _internal folder: you can replace them with your own builds.",
        "The AirPlay module (the uxplay folder, if present) is a separate program under GPL-3.0, see uxplay/README.txt.",
    ]
    (out / "THIRD-PARTY.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
