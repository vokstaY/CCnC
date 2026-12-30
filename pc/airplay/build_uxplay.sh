#!/usr/bin/env bash
# Builds UxPlay in MSYS2 (UCRT64) and puts it, together with the parts of GStreamer it needs,
# into a self-contained folder that sits next to CCnC.exe.
#   bash pc/airplay/build_uxplay.sh <output-folder>
set -euo pipefail

OUT="$(mkdir -p "$1" && cd "$1" && pwd)"
HERE="$(cd "$(dirname "$0")" && pwd)"
COMMIT="$(tr -d '[:space:]' < "$HERE/UXPLAY_COMMIT")"
PREFIX="${MINGW_PREFIX:?run this in MSYS2 UCRT64}"
WORK="$(mktemp -d)"

echo "== UxPlay $COMMIT"
git init -q "$WORK/src"
cd "$WORK/src"
git remote add origin https://github.com/FDH2/UxPlay.git
git fetch -q --depth 1 origin "$COMMIT"
git checkout -q FETCH_HEAD
git apply --ignore-whitespace "$HERE/uxplay-ccnc.patch"
# UxPlay has its own mDNS (default since 1.74), so the PC does not need Bonjour
# NO_MARCH_NATIVE: otherwise UxPlay is built for the CI server's CPU and crashes with
# 0xC000001D (illegal instruction) on PCs with an older processor
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DNO_MARCH_NATIVE=ON
cmake --build build
# uxplay.exe must not contain AVX/AVX-512, some processors do not have them
if objdump -d build/uxplay.exe | grep -qE '%[yz]mm[0-9]'; then
  echo "uxplay.exe contains AVX instructions: check -march"; exit 1
fi

# --- Minimal FFmpeg and gst-libav ---
# gst-libav from MSYS2 pulls in a full FFmpeg with dozens of codecs (>100 MB of DLLs), while UxPlay
# only needs the AAC-ELD (mirroring) and ALAC (music) audio decoders. It does not decode video:
# H.264 goes to CCnC over RTP. So we build FFmpeg with just those two decoders, and
# gst-libav of the same version as GStreamer in MSYS2.
FF_VER="$(pacman -Si "${MINGW_PACKAGE_PREFIX}-ffmpeg" | awk -F': *' '/^Version/{print $2; exit}')"
FF_VER="${FF_VER#*:}"; FF_VER="${FF_VER%-*}"   # "1:8.0.1-2" -> "8.0.1"
GST_VER="$(pkg-config --modversion gstreamer-1.0)"
FF="$WORK/ffmpeg-prefix"
echo "== FFmpeg $FF_VER (minimal), gst-libav $GST_VER"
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

# GStreamer plugins for RTP mode: UxPlay does not show anything itself, it only
# packs video into RTP and decodes audio. It checks for playback and autodetect at startup.
PLUGINS="coreelements app playback typefindfunctions autodetect videoparsersbad audioparsers
  rtp udp audioconvert audioresample volume"
for p in $PLUGINS; do
  f="$PREFIX/lib/gstreamer-1.0/libgst$p.dll"
  if [ -f "$f" ]; then cp "$f" "$OUT/lib/gstreamer-1.0/"; else echo "warning: missing plugin $p"; fi
done

# All MSYS2 DLLs that uxplay and the plugins depend on.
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

# Licences: UxPlay is GPL-3.0, GStreamer/FFmpeg are LGPL and others.
cp LICENSE "$OUT/licenses/UxPlay-LICENSE.txt"
cp "$HERE/uxplay-ccnc.patch" "$OUT/licenses/"
cp "$WORK/ffmpeg/COPYING.LGPLv2.1" "$OUT/licenses/FFmpeg-LGPL-2.1.txt"
cp "$WORK/gst/subprojects/gst-libav/COPYING" "$OUT/licenses/gst-libav-COPYING.txt"
cp "$HERE/build_uxplay.sh" "$HERE/UXPLAY_COMMIT" "$OUT/licenses/"
cp "$HERE/../licenses/"{GPL-3.0,LGPL-2.1,LGPL-3.0}.txt "$OUT/licenses/"
# Everything else comes from MSYS2: find the package of each file, save its licences and exact version.
LIST="$OUT/licenses/MSYS2-PACKAGES.txt"
echo "Libraries from MSYS2 (sources: https://packages.msys2.org, https://repo.msys2.org/mingw/sources/):" > "$LIST"
ORIGINALS=()
for f in "$OUT"/bin/* "$OUT"/lib/gstreamer-1.0/*.dll "$OUT"/libexec/gstreamer-1.0/*.exe; do
  src="$PREFIX/${f#"$OUT"/}"
  # our own builds (UxPlay, FFmpeg, gst-libav) are described in README.txt
  if [ -f "$src" ] && cmp -s "$f" "$src"; then ORIGINALS+=("$src"); fi
done
[ "${#ORIGINALS[@]}" -gt 0 ] || { echo "could not identify the MSYS2 packages"; exit 1; }
# pacman starts slowly, so ask about all files at once
mapfile -t PACKAGES < <(pacman -Qqo "${ORIGINALS[@]}" | sort -u)
LC_ALL=C pacman -Qi "${PACKAGES[@]}" | awk -F' *: ' '
  /^(Name|Version|URL|Licenses)/{printf "%s%s", (n++ ? " | " : ""), $2}
  /^$/{if (n) print ""; n=0}' >> "$LIST"
pacman -Ql "${PACKAGES[@]}" | { grep "/share/licenses/.*[^/]$" || true; } | while read -r pkg lic; do
  mkdir -p "$OUT/licenses/${pkg#"$MINGW_PACKAGE_PREFIX"-}"
  cp "$lic" "$OUT/licenses/${pkg#"$MINGW_PACKAGE_PREFIX"-}/"
done
cat > "$OUT/README.txt" <<TXT
AirPlay module for CCnC.

uxplay.exe is built from UxPlay (https://github.com/FDH2/UxPlay), licence GPL-3.0,
commit $COMMIT, with a small patch: licenses/uxplay-ccnc.patch (unbuffered output, network choice for mDNS).
UxPlay source code: https://github.com/FDH2/UxPlay/tree/$COMMIT
FFmpeg $FF_VER (LGPL-2.1) is built from https://github.com/FFmpeg/FFmpeg/tree/n$FF_VER with only the AAC
and ALAC decoders, gst-libav $GST_VER from https://github.com/GStreamer/gstreamer/tree/$GST_VER/subprojects/gst-libav
(build options are in licenses/build_uxplay.sh). GStreamer, GLib and the other
libraries come from MSYS2; exact versions and licences are in licenses/MSYS2-PACKAGES.txt.
To rebuild the module yourself: licenses/build_uxplay.sh (run it in MSYS2 UCRT64).
TXT

echo "== Largest files:"
(cd "$OUT" && find . -type f -printf '%s %p\n' | sort -rn | head -25 | awk '{printf "%8.1f MB  %s\n", $1/1048576, $2}')
echo "== Done: $OUT ($(du -sh "$OUT" | cut -f1), $(ls "$OUT/bin" | wc -l) files in bin)"
