# Building

You need 64-bit Windows and Python 3.11 or later. About 1 GB of free disk space is enough. Use a
normal terminal, not an administrator one.

    python -m venv .venv
    .venv\Scripts\python -m pip install -r packaging\requirements.txt
    .venv\Scripts\python build.py app

This writes `dist\UO-Demo-Clipper-VERSION.zip`, which is what players download. The version comes
from `pyproject.toml`. FFmpeg is in the repository with its source, so nothing is
downloaded except PyInstaller. To rebuild FFmpeg itself, see `third_party/ffmpeg/README.md`.

## Running from source

    python build.py ffmpeg          # once: copies FFmpeg into tools\ffmpeg
    python -m uoclip.app            # the window
    python -m uoclip --help         # the command line

## Tests

    python -m unittest discover tests       # seconds, needs no demos or game
    python tests/full_check.py              # minutes, compares with reference/ on your demos

## Making a release

1. Raise `version` in `pyproject.toml`, run the tests, commit, and tag the commit.
2. Run `build.py app`, and try the zip on a real demo.
3. Push the tag, create the release from it, and attach the zip.

GitHub adds a "Source code" archive of the tagged commit to every release. The licences need it:
it holds this project's source and the complete source of FFmpeg and x264. So always release from
the exact commit you built, never delete `third_party`, and don't move those files to Git LFS,
which GitHub leaves out of the archive by default.
