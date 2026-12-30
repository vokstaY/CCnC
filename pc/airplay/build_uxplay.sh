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
git apply --ignore-whitespace "$HERE/uxplay-ccnc.patch"
# свой mDNS внутри UxPlay (по умолчанию с 1.74): Bonjour на ПК не нужен
# NO_MARCH_NATIVE: иначе UxPlay собирается под процессор CI-сервера и на ПК со
# старым процессором падает с 0xC000001D (недопустимая инструкция)
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DNO_MARCH_NATIVE=ON
cmake --build build
# uxplay.exe не должен содержать AVX/AVX-512 (их нет на части процессоров)
if objdump -d build/uxplay.exe | grep -qE '%[yz]mm[0-9]'; then
  echo "uxplay.exe содержит AVX-инструкции: проверьте -march"; exit 1
fi

# --- Минимальный FFmpeg и gst-libav ---
# gst-libav из MSYS2 тянет полный FFmpeg с десятками кодеков (>100 МБ DLL), а UxPlay
# нужны только декодеры звука AAC-ELD (зеркалирование) и ALAC (музыка). Видео он не
# декодирует: H.264 уходит по RTP в CCnC. Поэтому собираем FFmpeg только с ними и
# gst-libav той же версии, что и GStreamer из MSYS2.
FF_VER="$(pacman -Si "${MINGW_PACKAGE_PREFIX}-ffmpeg" | awk -F': *' '/^Version/{print $2; exit}')"
FF_VER="${FF_VER#*:}"; FF_VER="${FF_VER%-*}"   # "1:8.0.1-2" -> "8.0.1"
GST_VER="$(pkg-config --modversion gstreamer-1.0)"
FF="$WORK/ffmpeg-prefix"
echo "== FFmpeg $FF_VER (минимальный), gst-libav $GST_VER"
git clone -q --depth 1 -b "n$FF_VER" https://github.com/FFmpeg/FFmpeg.git "$WORK/ffmpeg"
(cd "$WORK/ffmpeg" && ./configure --prefix="$FF" --enable-shared --disable-static \
   --disable-programs --disable-doc --disable-everything --disable-autodetect --disable-network \
   --disable-avdevice --disable-swscale --disable-x86asm \
   --enable-decoder=aac,aac_latm,alac --enable-parser=aac && make -j"$(nproc)" && make install) > "$WORK/ffmpeg.log" 2>&1 \
  || { tail -50 "$WORK/ffmpeg.log"; exit 1; }
git clone -q --depth 1 --filter=blob:none --sparse -b "$GST_VER" https://github.com/GStreamer/gstreamer.git "$WORK/gst"
(cd "$WORK/gst" && git sparse-checkout set subprojects/gst-libav)
PKG_CONFIG_PATH="$FF/lib/pkgconfig:${PKG_CONFIG_PATH:-}" meson setup "$WORK/gst-libav-build" \
  "$WORK/gst/subprojects/gst-libav" --buildtype=release -Ddoc=disabled -Dtests=disabled
ninja -C "$WORK/gst-libav-build"

mkdir -p "$OUT/bin" "$OUT/lib/gstreamer-1.0" "$OUT/libexec/gstreamer-1.0" "$OUT/licenses"
cp "$FF"/bin/*.dll "$OUT/bin/"
cp "$WORK/gst-libav-build/ext/libav/libgstlibav.dll" "$OUT/lib/gstreamer-1.0/"
cp build/uxplay.exe "$OUT/bin/"
cp "$PREFIX/bin/gst-inspect-1.0.exe" "$OUT/bin/"
cp "$PREFIX/libexec/gstreamer-1.0/gst-plugin-scanner.exe" "$OUT/libexec/gstreamer-1.0/"

# Плагины GStreamer для режима RTP: UxPlay ничего не показывает сам, а только
# пакует видео в RTP и декодирует звук. playback и autodetect он проверяет при запуске.
PLUGINS="coreelements app playback typefindfunctions autodetect videoparsersbad audioparsers
  rtp udp audioconvert audioresample volume"
for p in $PLUGINS; do
  f="$PREFIX/lib/gstreamer-1.0/libgst$p.dll"
  if [ -f "$f" ]; then cp "$f" "$OUT/lib/gstreamer-1.0/"; else echo "warning: нет плагина $p"; fi
done

# Все DLL из MSYS2, от которых зависят uxplay и плагины.
export PATH="$OUT/bin:$PATH"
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
cp "$HERE/uxplay-ccnc.patch" "$OUT/licenses/"
cp "$WORK/ffmpeg/COPYING.LGPLv2.1" "$OUT/licenses/FFmpeg-LGPL-2.1.txt"
cp "$WORK/gst/subprojects/gst-libav/COPYING" "$OUT/licenses/gst-libav-COPYING.txt"
cp "$HERE/build_uxplay.sh" "$HERE/UXPLAY_COMMIT" "$OUT/licenses/"
cp "$HERE/../licenses/"{GPL-3.0,LGPL-2.1,LGPL-3.0}.txt "$OUT/licenses/"
# Остальное взято из MSYS2: находим пакет каждого файла, кладём его лицензии и точную версию.
LIST="$OUT/licenses/MSYS2-PACKAGES.txt"
echo "Библиотеки из MSYS2 (исходники: https://packages.msys2.org, https://repo.msys2.org/mingw/sources/):" > "$LIST"
ORIGINALS=()
for f in "$OUT"/bin/* "$OUT"/lib/gstreamer-1.0/*.dll "$OUT"/libexec/gstreamer-1.0/*.exe; do
  src="$PREFIX/${f#"$OUT"/}"
  # свои сборки (UxPlay, FFmpeg, gst-libav) описаны в README.txt
  if [ -f "$src" ] && cmp -s "$f" "$src"; then ORIGINALS+=("$src"); fi
done
[ "${#ORIGINALS[@]}" -gt 0 ] || { echo "не удалось определить пакеты MSYS2"; exit 1; }
# pacman запускается медленно, поэтому спрашиваем обо всех файлах сразу
mapfile -t PACKAGES < <(pacman -Qqo "${ORIGINALS[@]}" | sort -u)
LC_ALL=C pacman -Qi "${PACKAGES[@]}" | awk -F' *: ' '
  /^(Name|Version|URL|Licenses)/{printf "%s%s", (n++ ? " | " : ""), $2}
  /^$/{if (n) print ""; n=0}' >> "$LIST"
pacman -Ql "${PACKAGES[@]}" | { grep "/share/licenses/.*[^/]$" || true; } | while read -r pkg lic; do
  mkdir -p "$OUT/licenses/${pkg#"$MINGW_PACKAGE_PREFIX"-}"
  cp "$lic" "$OUT/licenses/${pkg#"$MINGW_PACKAGE_PREFIX"-}/"
done
cat > "$OUT/README.txt" <<TXT
Модуль AirPlay для CCnC.

uxplay.exe собран из UxPlay (https://github.com/FDH2/UxPlay), лицензия GPL-3.0,
коммит $COMMIT, с маленьким патчем licenses/uxplay-ccnc.patch (вывод без буфера, выбор сети для mDNS).
Исходный код UxPlay: https://github.com/FDH2/UxPlay/tree/$COMMIT
FFmpeg $FF_VER (LGPL-2.1) собран из https://github.com/FFmpeg/FFmpeg/tree/n$FF_VER только с декодерами
AAC и ALAC, gst-libav $GST_VER — из https://github.com/GStreamer/gstreamer/tree/$GST_VER/subprojects/gst-libav
(параметры сборки — в licenses/build_uxplay.sh). GStreamer, GLib и остальные
библиотеки взяты из MSYS2, точные версии и лицензии — в licenses/MSYS2-PACKAGES.txt.
Чтобы пересобрать модуль самому: licenses/build_uxplay.sh (запускать в MSYS2 UCRT64).
TXT

echo "== Самые большие файлы:"
(cd "$OUT" && find . -type f -printf '%s %p\n' | sort -rn | head -25 | awk '{printf "%8.1f MB  %s\n", $1/1048576, $2}')
echo "== Готово: $OUT ($(du -sh "$OUT" | cut -f1), $(ls "$OUT/bin" | wc -l) файлов в bin)"
