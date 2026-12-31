"""Finds and runs FFmpeg."""
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .errors import CaptureError
from .stop import check as check_stop

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
COLOUR = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]


def find_ffmpeg(path=None):
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent / "tools"))
    bundled = root / "ffmpeg" / "ffmpeg.exe"
    path = path or (bundled if bundled.is_file() else shutil.which("ffmpeg"))
    if not path:
        raise CaptureError("FFmpeg was not found; run 'python build.py ffmpeg' or give --ffmpeg")
    if "window_exe" not in run([path, "-hide_banner", "-h", "filter=gfxcapture"], 20):
        raise CaptureError("this FFmpeg cannot record windows; version 8.1 or later is needed")
    return str(path)


def run(command, timeout, may_fail=False):
    """Runs FFmpeg to the end and returns what it printed."""
    try:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    except OSError as e:
        raise CaptureError(f"FFmpeg did not run: {e.strerror}") from e
    deadline = time.monotonic() + timeout
    try:
        while True:
            check_stop()
            try:
                output, _ = process.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() > deadline:
                    raise CaptureError("FFmpeg took too long, so it was stopped") from None
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    text = output.decode("utf-8", "replace")
    if process.returncode and not may_fail:
        raise CaptureError(f"FFmpeg failed: {last_line(text)}")
    return text


def last_line(text):
    lines = [x.strip() for x in re.split(r"[\r\n]+", text) if x.strip()]
    return lines[-1][:300] if lines else "no message"
