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

GitHub Actions tests and builds every push (`.github/workflows/build.yml`). To release:

1. Raise `version` in `pyproject.toml`, run `tests/full_check.py`, and try the program on a real
   demo, which GitHub cannot do.
2. Commit, then tag that commit with `v` and the version, and push both:

       git tag v0.1.0-beta.1
       git push origin main v0.1.0-beta.1

The release appears a few minutes later with the zip attached. A version with a hyphen, such as
`0.1.0-beta.1`, is marked as a pre-release.

GitHub adds a "Source code" archive of the tagged commit to every release. The licences need it:
it holds this project's source and the complete source of FFmpeg and x264. So never delete
`third_party`, and don't move those files to Git LFS, which GitHub leaves out of the archive by
default.
