# How to release CCnC

## Once: the Android signing key

Android installs an update only if it is signed with the same key. Before version 1.0.0 every release was signed with a new random key, so the old app has to be uninstalled once.

Do this on your own Windows PC. There is nothing to install.

1. Download [make-signing-key.ps1](https://github.com/vokstaY/CCnC/blob/main/tools/make-signing-key.ps1) with the "Download raw file" button at the top right of the code.
2. Open PowerShell (Start → `powershell`) and run
   `powershell -ExecutionPolicy Bypass -File "$HOME\Downloads\make-signing-key.ps1"`.
   A `CCnC-key` folder with three files appears in Documents.
3. On GitHub, open [Settings → Secrets and variables → Actions](https://github.com/vokstaY/CCnC/settings/secrets/actions)
   and click "New repository secret" twice. Each secret has the name of the file without `.txt`, and its value is the whole content of that file:
   `CCNC_KEYSTORE_BASE64` and `CCNC_KEYSTORE_PASSWORD`.
4. Make a backup: copy the whole `CCnC-key` folder to a USB drive and save the content of `CCNC_KEYSTORE_PASSWORD.txt` in a password manager.

**Never send this folder to anyone, including in a chat, and never put it in the repository.** Anyone with this key can publish a fake CCnC update,
and if you lose it, apps installed from GitHub can never be updated again.

When you create the app in Google Play, upload this same key to Play App Signing.
Then the Play and GitHub versions can update each other. If Google creates its own key, they will be incompatible.

## Every release

1. Change `__version__` in `pc/ccnc/__init__.py`. The Android version comes from the same place.
2. Merge the changes into `main` and wait for a green build.
3. Create a GitHub release with the tag `v` + version, for example `v1.0.1`. The build attaches `CCnC.apk`, `CCnC-windows.zip` and the two store files, `CCnC.aab` and `CCnC.msix`, by itself.
   It stops if the tag doesn't match the version or the key is missing.
4. Upload `CCnC.msix` from that release to Partner Center and `CCnC.aab` to Google Play. Neither file is meant to be installed by hand.

What to fill in: [Microsoft Store](store/microsoft-store.md), [Google Play](store/google-play.md).

## Licenses

- CCnC's code is under GPL-3.0 (`LICENSE`). The source of every release must be publicly available: a tag in a public repository is enough.
- `CCnC.exe` is built with our own FFmpeg (H.264 and Opus decoders only, LGPL) instead of the ready-made PyAV package, which contains x264 and x265.
  This makes the build smaller and the licensing simpler. The build fails if they get in.
- UxPlay (GPL-3.0) runs as a separate program. Its license, patch and build script are next to it.
- The list of components and the license texts are put into `licenses/` and `uxplay/licenses/` during the build.
