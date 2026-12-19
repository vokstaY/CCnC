#!/usr/bin/env bash
# Собирает UxPlay в MSYS2 (UCRT64) и складывает его вместе с нужной частью GStreamer
# в самодостаточную папку, которая лежит рядом с CCnC.exe.
#   bash pc/airplay/build_uxplay.sh <папка-назначения>
set -euo pipefail

OUT="$(mkdir -p "$1" && cd "$1" && pwd)"
HERE="$(cd "$(dirname "$0")" && pwd)"
COMMIT="$(tr -d '[:space:]' < "$HERE/UXPLAY_COMMIT")"
PREFIX="${MINGW_PREFIX:?запускать в MSYS2 UCRT64}"
WORK="$(mktemp -d)"

echo "== UxPlay $COMMIT"
git init -q "$WORK/src"
cd "$WORK/src"
git remote add origin https://github.com/FDH2/UxPlay.git
git fetch -q --depth 1 origin "$COMMIT"
git checkout -q FETCH_HEAD
git apply --ignore-whitespace "$HERE/uxplay-unbuffered.patch"
# свой mDNS внутри UxPlay (по умолчанию с 1.74): Bonjour на ПК не нужен
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build

mkdir -p "$OUT/bin" "$OUT/lib/gstreamer-1.0" "$OUT/libexec/gstreamer-1.0" "$OUT/licenses"
cp build/uxplay.exe "$OUT/bin/"
cp "$PREFIX/bin/gst-inspect-1.0.exe" "$OUT/bin/"
cp "$PREFIX/libexec/gstreamer-1.0/gst-plugin-scanner.exe" "$OUT/libexec/gstreamer-1.0/"

# Плагины GStreamer, которые использует UxPlay для зеркалирования экрана и звука.
PLUGINS="coreelements app playback typefindfunctions videoconvertscale videofilter videorate
  audioconvert audioresample volume level autodetect directsound wasapi wasapi2 d3d11 d3d12
  videoparsersbad audioparsers libav jpeg imagefreeze pango rtp rtpmanager udp isomp4"
for p in $PLUGINS; do
  f="$PREFIX/lib/gstreamer-1.0/libgst$p.dll"
  if [ -f "$f" ]; then cp "$f" "$OUT/lib/gstreamer-1.0/"; else echo "warning: нет плагина $p"; fi
done

# Все DLL из MSYS2, от которых зависят uxplay и плагины.
while :; do
  added=0
  for f in "$OUT"/bin/*.exe "$OUT"/bin/*.dll "$OUT"/lib/gstreamer-1.0/*.dll "$OUT"/libexec/gstreamer-1.0/*.exe; do
    [ -f "$f" ] || continue
    for dep in $(ldd "$f" | awk '{print $3}' | grep -i "^$PREFIX/bin/" || true); do
      name="$(basename "$dep")"
      if [ ! -f "$OUT/bin/$name" ]; then cp "$dep" "$OUT/bin/"; added=1; fi
    done
  done
  [ "$added" = 1 ] || break
done

# Лицензии: UxPlay — GPL-3.0, GStreamer/FFmpeg — LGPL и др.
cp LICENSE "$OUT/licenses/UxPlay-LICENSE.txt"
cp "$HERE/uxplay-unbuffered.patch" "$OUT/licenses/"
for pkg in gstreamer gst-plugins-base gst-plugins-good gst-plugins-bad gst-libav ffmpeg libplist openssl glib2; do
  d="$PREFIX/share/licenses/$pkg"
  [ -d "$d" ] && cp -r "$d" "$OUT/licenses/$pkg"
done
cat > "$OUT/README.txt" <<TXT
Модуль AirPlay для CCnC.

uxplay.exe собран из UxPlay (https://github.com/FDH2/UxPlay), лицензия GPL-3.0,
коммит $COMMIT, с маленьким патчем licenses/uxplay-unbuffered.patch (небуферизованный вывод в консоль).
Исходный код UxPlay: https://github.com/FDH2/UxPlay/tree/$COMMIT
Библиотеки GStreamer, FFmpeg, GLib и др. взяты из MSYS2 (https://packages.msys2.org),
их лицензии — в папке licenses.
TXT

echo "== Готово: $OUT ($(du -sh "$OUT" | cut -f1), $(ls "$OUT/bin" | wc -l) файлов в bin)"
