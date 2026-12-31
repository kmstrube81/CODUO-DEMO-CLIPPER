# FFmpeg

`ffmpeg.exe` is what the program uses to record and convert video. It is a small build made for
this project from the two source archives next to it, both unmodified:

| Archive | From | Commit |
| --- | --- | --- |
| `ffmpeg-c9f829d653.tar.xz` | https://github.com/FFmpeg/FFmpeg (8.1.4 and later fixes) | `c9f829d6537c35a5754b54464cc884e3ad4b69ac` |
| `x264-0480cb05fa.tar.xz` | https://code.videolan.org/videolan/x264 | `0480cb05fa188d37ae87e8f4fd8f1aea3711f7ee` |

These archives and `build.sh` are its complete source, as the GPL asks. **Keep them in the same
commit as the program they built.** FFmpeg built this way and x264 are under the GPL, version 2
or later. The compiler's own runtime libraries (GCC, mingw-w64) are also inside; their licences
are in `../licences` and allow it.

## Rebuilding

Only needed to change FFmpeg's version or options. It takes about 20 minutes and 1.5 GB of disk.

1. Install MSYS2 from https://www.msys2.org and open its **UCRT64** terminal.
2. `pacman -S --needed make diffutils pkgconf mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-nasm`
3. `bash build.sh`
4. Put the SHA-256 it prints in the main `build.py`.

The included program was built with GCC 16.2.0, NASM 3.02 and mingw-w64 14.0.0.r861. Another
compiler version gives a working program with a different checksum.
