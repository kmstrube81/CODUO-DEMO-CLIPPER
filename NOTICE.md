# Third-party material

## In the source

`uoclip/data/tables.json` (and the copy in `reference/`) contains data from:

- **vcod**, https://github.com/janost/vcod, GPL-3.0-or-later: network field tables.
- **cod-demo-radar**, https://github.com/sunspinx/cod-demo-radar, AGPL-3.0: Huffman tree.

## In the packaged program

- **FFmpeg**, https://ffmpeg.org, with **x264**, https://www.videolan.org/developers/x264.html,
  GPL-2.0-or-later: a separate program in `_internal/ffmpeg`. Its complete source and build
  script are in `third_party/ffmpeg` in this project's source, which is offered for download
  wherever this program is, as "Source code" on the same release page.
- The runtime libraries of **GCC** (GPL-3.0 with an exception for compiled programs) and
  **mingw-w64** (permissive), inside FFmpeg.
- **Python**, https://www.python.org, PSF licence, with the libraries it includes, and
  **Tcl/Tk**, https://www.tcl.tk, BSD-style.
- **PyInstaller**'s start-up code, https://pyinstaller.org, GPL-2.0 with an exception that allows
  use in any program.

The licence texts are in the `licences` folder (`third_party/licences` in the source).

Call of Duty is a trademark of its owner. This project is unofficial and contains no game files.
