# CCnC — CastCastandCast

See your phone's screen **and hear its sound** on a Windows PC, over Wi-Fi or a cable.
No USB debugging, no ADB, no drivers: just two ordinary apps.
**iPhone and iPad** work too: the PC receives iOS's built-in Screen Mirroring (AirPlay), so there is nothing to install on the iPhone.

| Part | Folder | Built with |
|---|---|---|
| Phone app | `android/` | Kotlin, MediaProjection, MediaCodec (H.264), AudioPlaybackCapture |
| PC app | `pc/` | Python, PySide6 (Qt), PyAV (FFmpeg), sounddevice |
| AirPlay receiver (iPhone/iPad) | `pc/airplay/`, `pc/ccnc/airplay*.py` | [UxPlay](https://github.com/FDH2/UxPlay) + GStreamer in a separate process, video and sound sent to the CCnC window over RTP |

## How to use it

1. Get the files from [**Releases**](https://github.com/vokstaY/CCnC/releases/latest). Install `CCnC.apk` on the phone.
   On the PC, unpack the whole `CCnC-windows.zip` and run `CCnC.exe`.
   Keep the `_internal` and `uxplay` folders next to `CCnC.exe`: the app won't start without the first one, and AirPlay won't work without the second.
2. On the phone, tap **Start sharing** and allow screen recording.
3. The phone shows up on the PC by itself: click **Show**. The first time, confirm the PC on the phone by tapping **Allow**.

**Over a cable:** connect the phone with a USB cable and turn on
*Settings → Hotspot & tethering → USB tethering* on the phone. The rest is the same as over Wi-Fi.

### iPhone / iPad (AirPlay)

1. In CCnC on the PC, open the **iPhone** tab. The receiver turns on by itself.
   The first time, Windows asks about the firewall: allow access for **private networks**. That takes administrator rights; the Microsoft Store version doesn't need this step.
2. On the iPhone, open *Control Center → Screen Mirroring* and choose **CCnC (PC name)**.
3. The picture and sound appear in the CCnC window, with the same controls as for Android:
   stop, full screen, mute and volume.
4. If the PC uses a VPN or several networks and the iPhone can't see it, click **Computer not in the list?**
   and choose the network the iPhone is on. You can also copy a diagnostic report or turn the receiver off there.

If the PC doesn't appear in Screen Mirroring: the iPhone and the PC must be on the same Wi-Fi network, the network must be
set to Private rather than Public in Windows, and client isolation must be off in the router
(guest networks often have it on). You don't need Bonjour, because UxPlay has its own mDNS.
AirPlay works over the network only, not over a cable.

Keys in the viewer window: `F11` or a double click for full screen, `Esc` to leave it, `M` for sound, `I` for resolution, frame rate and bitrate.

## Requirements and limits

- Android **10 or later** (earlier versions can't capture the phone's sound).
- Some apps don't allow their sound to be captured (some streaming services, calls), so you won't hear them.
- Since Android 15 QPR1, the system stops the cast whenever the phone is locked, and there is no way around it.
  CCnC keeps the screen on while sharing; after a lock you have to start again.
- Sound keeps playing on the phone too. Turn the phone's volume down if it bothers you.
- You can't control the phone from the PC: Android doesn't allow it without ADB.
- AirPlay: sound and picture are not synchronized with each other (the same goes for Android), which keeps the delay low.
- AirPlay: Apple's protocol is closed, and UxPlay is the result of reverse engineering. An iOS update could break it
  until UxPlay is updated. Playing a video "to AirPlay" from YouTube and similar apps (as opposed to Screen Mirroring) is not supported.
- Only one PC can be connected at a time. The phone asks before letting in a new PC and remembers the ones you allow.
- The connection between an Android phone and the PC is encrypted (TLS 1.3). Devices on the same network can still see the phone's name, so CCnC is meant for home and work networks.

## Building from source

**Phone:** open `android/` in Android Studio or run `./gradlew assembleRelease`.

**PC:**
```bash
cd pc
pip install -r requirements.txt
python main.py
```
Windows EXE: `cd pc && pyinstaller --noconfirm ccnc.spec` (leaves out the parts of Qt that CCnC doesn't use).

**AirPlay module:** in [MSYS2](https://www.msys2.org) (UCRT64), install the packages listed in `.github/workflows/build.yml`
and run `bash pc/airplay/build_uxplay.sh pc/uxplay`. On Linux you can install `uxplay` from your distribution,
and CCnC will find it in `PATH`. Set `CCNC_UXPLAY` to use another path and `CCNC_UXPLAY_ARGS` to pass extra uxplay options.

**Testing without a phone:** `python tools/fake_phone.py` simulates a phone (test picture and a 440 Hz tone; needs `openssl` in `PATH`),
and `python pc/tests/test_stream.py` is an automated end-to-end test. `python tools/emulator_test.py CCnC.apk` casts from the real app in an Android emulator.

How to publish a new version and sign the APK: [docs/release.md](docs/release.md).

## Protocol

The phone is the server. Discovery: the PC sends UDP `CCNC?` to port 27184, and the phone answers `CCNC!|name|port|busy`.
Stream: TCP 27183 with TLS 1.3, the phone's certificate is self-signed; after a handshake the phone sends packets of `u8 type | i64 pts | u32 length | data`
(H.264 Annex-B and 48 kHz stereo Opus). Details are in `android/.../Protocol.kt` and `pc/ccnc/protocol.py`.

## License and privacy

CCnC is distributed under the [GNU GPL version 3](LICENSE): you may use, change and share the code, but if you distribute
modified versions, they must be open under GPL-3.0 too. There is no warranty.

Licenses of third-party components ship with the Windows build (`licenses/THIRD-PARTY.txt` and `uxplay/licenses/`):
UxPlay is under GPL-3.0, Qt/PySide6 under LGPL-3.0, FFmpeg under LGPL-2.1, and the Onest font under OFL-1.1 (`pc/ccnc/fonts/OFL.txt`).
FFmpeg for `CCnC.exe` is built with only the H.264 decoder (`pc/ffmpeg/`).

CCnC does not collect any data: [privacy policy](docs/privacy.md).
