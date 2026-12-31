"""Builds the program for people without Python. See BUILDING.md.

    python build.py ffmpeg      copy the bundled FFmpeg, to run from source
    python build.py app         build dist/UO-Demo-Clipper-VERSION.zip
"""
import hashlib
import importlib.util
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FFMPEG = ROOT / "third_party" / "ffmpeg"
FFMPEG_SHA256 = "0bdb03fa1e3f5f966b3d73e794d0d48cf5d440314fe839daaca982ac856be0a9"
NAME = "UO Demo Clipper"


def ffmpeg():
    program = FFMPEG / "ffmpeg.exe"
    if hashlib.sha256(program.read_bytes()).hexdigest() != FFMPEG_SHA256:
        sys.exit("third_party/ffmpeg/ffmpeg.exe is not the expected file. If you rebuilt it, "
                 "put its SHA-256 in build.py")
    folder = ROOT / "tools" / "ffmpeg"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(program, folder)
    extra = [p.name for p in folder.iterdir() if p.name != program.name]
    if extra:
        sys.exit(f"tools/ffmpeg has files that do not belong in a build: {', '.join(extra)}")
    print("FFmpeg is ready in tools/ffmpeg")


def app():
    if sys.platform != "win32":
        sys.exit("the program can only be built on Windows")
    if not importlib.util.find_spec("PyInstaller"):
        sys.exit("run: python -m pip install -r packaging/requirements.txt")
    ffmpeg()
    dist, work = ROOT / "dist", ROOT / "build"
    made = work / "app"         # not in dist, where a copy may be in use
    dist.mkdir(exist_ok=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--log-level", "WARN", "--distpath", made, "--workpath", work,
                    ROOT / "packaging" / "uoclip.spec"], check=True, cwd=ROOT)
    folder = made / NAME
    shutil.copytree(ROOT / "tools" / "ffmpeg", folder / "_internal" / "ffmpeg")
    for name in ("LICENSE", "NOTICE.md", "README.md"):
        shutil.copy(ROOT / name, folder / (name if "." in name else name + ".txt"))
    shutil.copytree(ROOT / "third_party" / "licences", folder / "licences")
    shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", folder / "licences" / "python.txt")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    output = dist / f"{NAME.replace(' ', '-')}-{version}.zip"
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                z.write(path, path.relative_to(made))
    print(f"Wrote {output} ({output.stat().st_size / 1e6:.0f} MB)")
    print(f"SHA-256 {hashlib.sha256(output.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    jobs = {"ffmpeg": ffmpeg, "app": app}
    if len(sys.argv) != 2 or sys.argv[1] not in jobs:
        sys.exit(__doc__)
    jobs[sys.argv[1]]()
