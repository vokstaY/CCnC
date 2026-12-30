#!/usr/bin/env bash
# Собирает в MSYS2 (UCRT64) маленький FFmpeg для CCnC.exe: только декодер H.264.
#   bash pc/ffmpeg/build_ffmpeg.sh <папка-назначения>
# Зачем: готовый пакет PyAV с PyPI несёт x264, x265 и десятки других кодеков.
# CCnC только декодирует H.264, поэтому эта сборка намного меньше и целиком под LGPL-2.1.
set -euo pipefail

mkdir -p "$1"
OUT="$(cd "$1" && pwd)"
HERE="$(cd "$(dirname "$0")" && pwd)"
VERSION="$(tr -d '[:space:]' < "$HERE/FFMPEG_VERSION")"
WORK="$(mktemp -d)"

git clone -q --depth 1 -b "n$VERSION" https://github.com/FFmpeg/FFmpeg.git "$WORK/ffmpeg"
cd "$WORK/ffmpeg"
CONFIGURE=(--enable-shared --disable-static --disable-programs --disable-doc
  --disable-everything --disable-autodetect --disable-network
  --enable-w32threads --extra-ldflags=-static-libgcc
  --enable-decoder=h264 --enable-parser=h264)
{ ./configure --prefix="$OUT" "${CONFIGURE[@]}" && make -j"$(nproc)" && make install; } > "$WORK/log" 2>&1 \
  || { tail -50 "$WORK/log" ffbuild/config.log; exit 1; }
grep -q '^License: LGPL version 2.1' "$WORK/log" || { grep '^License' "$WORK/log"; echo "ожидалась LGPL 2.1"; exit 1; }
# библиотеки импорта для MSVC FFmpeg кладёт рядом с DLL
mv "$OUT"/bin/*.lib "$OUT/lib/"
cp COPYING.LGPLv2.1 "$OUT/LICENSE.txt"
cat > "$OUT/SOURCE.txt" <<TXT
FFmpeg $VERSION, LGPL-2.1-or-later, без изменений.
Исходный код: https://github.com/FFmpeg/FFmpeg/tree/n$VERSION
Параметры сборки: ./configure ${CONFIGURE[*]}
TXT
ls -la "$OUT/bin" "$OUT/lib"
