"""Finds and runs FFmpeg."""
import re
import shutil
import subprocess
from pathlib import Path

from .errors import CaptureError

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
COLOUR = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]


def find_ffmpeg(path=None):
    bundled = Path(__file__).parent.parent / "tools" / "ffmpeg" / "ffmpeg.exe"
    path = path or (bundled if bundled.is_file() else shutil.which("ffmpeg"))
    if not path:
        raise CaptureError("FFmpeg was not found; put it in tools/ffmpeg or give --ffmpeg")
    if "window_exe" not in run([path, "-hide_banner", "-h", "filter=gfxcapture"], 20):
        raise CaptureError("this FFmpeg cannot record windows; version 8.1 or later is needed")
    return str(path)


def run(command, timeout, may_fail=False):
    """Runs FFmpeg to the end and returns what it printed."""
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CaptureError(f"FFmpeg did not run: {e}") from e
    text = done.stdout.decode("utf-8", "replace")
    if done.returncode and not may_fail:
        raise CaptureError(f"FFmpeg failed: {last_line(text)}")
    return text


def last_line(text):
    lines = [x.strip() for x in re.split(r"[\r\n]+", text) if x.strip()]
    return lines[-1][:300] if lines else "no message"
