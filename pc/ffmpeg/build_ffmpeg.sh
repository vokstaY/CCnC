#!/usr/bin/env bash
# Builds a small FFmpeg for CCnC.exe in MSYS2 (UCRT64): H.264 and Opus decoders only.
#   bash pc/ffmpeg/build_ffmpeg.sh <output-folder>
# Why: the ready-made PyAV package on PyPI ships x264, x265 and dozens of other codecs.
# CCnC only decodes H.264 and Opus, so this build is much smaller and entirely under LGPL-2.1.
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
  --enable-decoder=h264,opus --enable-parser=h264)
{ ./configure --prefix="$OUT" "${CONFIGURE[@]}" && make -j"$(nproc)" && make install; } > "$WORK/log" 2>&1 \
  || { tail -50 "$WORK/log" ffbuild/config.log; exit 1; }
grep -q '^License: LGPL version 2.1' "$WORK/log" || { grep '^License' "$WORK/log"; echo "expected LGPL 2.1"; exit 1; }
# FFmpeg puts the MSVC import libraries next to the DLLs
mv "$OUT"/bin/*.lib "$OUT/lib/"
cp COPYING.LGPLv2.1 "$OUT/LICENSE.txt"
cat > "$OUT/SOURCE.txt" <<TXT
FFmpeg $VERSION, LGPL-2.1-or-later, unmodified.
Source code: https://github.com/FFmpeg/FFmpeg/tree/n$VERSION
Build options: ./configure ${CONFIGURE[*]}
TXT
ls -la "$OUT/bin" "$OUT/lib"
