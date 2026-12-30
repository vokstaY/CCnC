"""Builds the MSIX for Microsoft Store from a finished CCnC folder (needs the Windows SDK).

python pc/msix/build_msix.py <CCnC folder> <work folder> <CCnC.msix>

DisplayName must match the name reserved in the Store exactly. Name and publisher come from identity.json (Partner Center → Product identity). While they are empty
or the version is 0.x, the result is a test package with a made-up publisher that cannot be uploaded to the Store.
There is no need to sign the package, the Store does that itself.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
PC = HERE.parent
TEST_IDENTITY = {"Name": "CCnC.Test", "Publisher": "CN=CCnC Test", "PublisherDisplayName": "CCnC Test"}

MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
         xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
         xmlns:desktop2="http://schemas.microsoft.com/appx/manifest/desktop/windows10/2"
         xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
         IgnorableNamespaces="uap desktop2 rescap">
  <Identity Name="{Name}" Publisher="{Publisher}" Version="{version}" ProcessorArchitecture="x64" />
  <Properties>
    <DisplayName>{DisplayName}</DisplayName>
    <PublisherDisplayName>{PublisherDisplayName}</PublisherDisplayName>
    <Logo>Assets\\StoreLogo.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.17763.0" MaxVersionTested="10.0.26100.0" />
  </Dependencies>
  <Resources>
    <Resource Language="en-US" />
    <Resource Language="ru-RU" />
    <Resource Language="es-ES" />
  </Resources>
  <Applications>
    <Application Id="CCnC" Executable="CCnC.exe" EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements DisplayName="CCnC" Description="Your phone's screen and sound on your computer"
                          BackgroundColor="transparent"
                          Square150x150Logo="Assets\\Square150x150Logo.png"
                          Square44x44Logo="Assets\\Square44x44Logo.png" />
    </Application>
  </Applications>
  <Extensions>
    <!-- iPhone casting: without these rules Windows asks about the firewall. Home and work networks only. -->
    <desktop2:Extension Category="windows.firewallRules">
      <desktop2:FirewallRules Executable="uxplay\\bin\\uxplay.exe">
        <desktop2:Rule Direction="in" IPProtocol="TCP" Profile="domainAndPrivate" />
        <desktop2:Rule Direction="in" IPProtocol="UDP" Profile="domainAndPrivate" />
      </desktop2:FirewallRules>
    </desktop2:Extension>
  </Extensions>
  <Capabilities>
    <rescap:Capability Name="runFullTrust" />
  </Capabilities>
</Package>
"""


def app_version() -> tuple[int, int, int]:
    text = (PC / "ccnc" / "__init__.py").read_text(encoding="utf-8")
    return tuple(map(int, re.search(r'__version__ = "(\d+)\.(\d+)\.(\d+)"', text).groups()))


def manifest() -> str:
    identity = json.loads((HERE / "identity.json").read_text(encoding="utf-8"))
    major, minor, patch = app_version()
    # The Store rejects 0.x versions, and without a name and publisher nothing can be uploaded to it
    if not all(identity.values()) or major == 0:
        print("::warning::Test MSIX, not for the Store: fill in identity.json and raise the version to 1.0.0")
        identity, major = {**identity, **TEST_IDENTITY}, major or 1
    fields = {k: escape(v, {'"': "&quot;"}) for k, v in identity.items()}
    return MANIFEST.format(version=f"{major}.{minor}.{patch}.0", **fields)


def logos(out: Path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    svg = QSvgRenderer(str(PC / "assets" / "ccnc.svg"))
    out.mkdir(parents=True, exist_ok=True)

    def save(name: str, size: int):
        img = QImage(size, size, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        svg.render(p)
        p.end()
        if not img.save(str(out / name)):
            sys.exit(f"could not save {name}")

    for base, size in (("StoreLogo", 50), ("Square44x44Logo", 44), ("Square150x150Logo", 150)):
        for scale in (100, 200, 400):
            save(f"{base}.scale-{scale}.png", size * scale // 100)
    for size in (16, 24, 32, 48, 256):  # taskbar and Start menu
        save(f"Square44x44Logo.targetsize-{size}_altform-unplated.png", size)


def sdk_tool(name: str) -> str:
    root = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits" / "10" / "bin"
    found = sorted(root.glob(f"10.*/x64/{name}"))
    if not found:
        sys.exit(f"{name} not found: install the Windows SDK")
    return str(found[-1])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    package, layout, msix = (Path(a).resolve() for a in sys.argv[1:4])
    shutil.copytree(package, layout)
    logos(layout / "Assets")
    (layout / "AppxManifest.xml").write_text(manifest(), encoding="utf-8")
    config = layout.parent / "priconfig.xml"
    makepri = sdk_tool("makepri.exe")
    subprocess.run([makepri, "createconfig", "/cf", config, "/dq", "en-US", "/o"], check=True)
    # keep everything in one resources.pri: otherwise makepri moves large icons into separate packages
    config.write_bytes(re.sub(rb"<packaging>.*?</packaging>", b"", config.read_bytes(), flags=re.S))
    # index only Assets: the program folder is full of unrelated files
    pri_root = layout.parent / "pri-root"
    shutil.copytree(layout / "Assets", pri_root / "Assets")
    subprocess.run([makepri, "new", "/pr", pri_root, "/cf", config, "/mn", layout / "AppxManifest.xml",
                    "/of", layout / "resources.pri", "/o"], check=True)
    if list(layout.glob("resources.*.pri")):
        sys.exit("makepri split the resources into several files")
    subprocess.run([sdk_tool("makeappx.exe"), "pack", "/d", layout, "/p", msix, "/o"],
                   check=True, stdout=subprocess.DEVNULL)
    print(f"{msix}: {msix.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
