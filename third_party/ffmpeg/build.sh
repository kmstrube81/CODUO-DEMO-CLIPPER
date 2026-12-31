#!/bin/bash
# Builds ffmpeg.exe from the two source archives in this folder. See README.md.
#     bash build.sh [work folder]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=${1:-$(mktemp -d)}
mkdir -p "$work"
cd "$work"
rm -rf ffmpeg-src x264-src x264-build ffmpeg-build prefix
mkdir ffmpeg-src x264-src x264-build ffmpeg-build
tar xJf "$here/ffmpeg-c9f829d653.tar.xz" -C ffmpeg-src --strip-components=1
tar xJf "$here/x264-0480cb05fa.tar.xz" -C x264-src --strip-components=1
echo "8.1.4-c9f829d653-uoclip" > ffmpeg-src/VERSION
prefix=$work/prefix

(cd x264-build
 ../x264-src/configure --prefix="$prefix" --enable-static --disable-cli --disable-opencl \
     --bit-depth=8 --chroma-format=420
 make -j"$(nproc)"
 make install) > x264.log 2>&1

(cd ffmpeg-build
 PKG_CONFIG_PATH=$prefix/lib/pkgconfig ../ffmpeg-src/configure --pkg-config-flags=--static \
     --enable-gpl --enable-libx264 --disable-autodetect --enable-d3d11va \
     --disable-w32threads --enable-pthreads --disable-network --disable-doc --disable-debug \
     --disable-ffplay --disable-ffprobe --extra-ldflags=-static
 grep -q "define CONFIG_GFXCAPTURE_FILTER 1" config_components.h   # needs recent headers
 make -j"$(nproc)" ffmpeg.exe
 strip ffmpeg.exe) > ffmpeg.log 2>&1

cp ffmpeg-build/ffmpeg.exe "$here/ffmpeg.exe"
sha256sum "$here/ffmpeg.exe"
