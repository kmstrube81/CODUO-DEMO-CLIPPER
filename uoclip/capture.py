"""Records the game window with FFmpeg, and turns recordings into a trimmed MP4."""
import ctypes
import re
import shutil
import statistics
import subprocess
import time
from pathlib import Path

from .errors import CaptureError

FPS = 60
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_COLOUR = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]


def find_ffmpeg(path=None):
    bundled = Path(__file__).parent.parent / "tools" / "ffmpeg" / "ffmpeg.exe"
    path = path or (bundled if bundled.is_file() else shutil.which("ffmpeg"))
    if not path:
        raise CaptureError("FFmpeg was not found; put it in tools/ffmpeg or give --ffmpeg")
    help_text = _run([path, "-hide_banner", "-h", "filter=gfxcapture"], 20)
    if "window_exe" not in help_text:
        raise CaptureError("this FFmpeg cannot record windows; version 8.1 or later is needed")
    return str(path)


def _run(command, timeout):
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout,
                              creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CaptureError(f"FFmpeg did not run: {e}") from e
    text = done.stdout.decode("utf-8", "replace")
    if done.returncode:
        raise CaptureError(f"FFmpeg failed: {_last_line(text)}")
    return text


def _last_line(text):
    lines = [x.strip() for x in re.split(r"[\r\n]+", text) if x.strip()]
    return lines[-1][:300] if lines else "no message"


def _wall_offset():
    """Seconds to add to the system clock, which FFmpeg reports, to get perf_counter."""
    now = ctypes.c_ulonglong()
    before = time.perf_counter()
    ctypes.windll.kernel32.GetSystemTimePreciseAsFileTime(ctypes.byref(now))
    after = time.perf_counter()
    return (before + after) / 2 - (now.value / 1e7 - 11644473600)


def first_frame_time(log):
    """When the video's first frame was shown, by the system clock.

    FFmpeg counts from the first frame, so every frame gives an estimate: the time it was
    handled minus its position. The median ignores frames that were held up.
    """
    estimates = [float(x) / 1e6 for x in re.findall(r"^(?:\[.*?\] )?(\d{15,17}\.\d+)\s*$", log,
                                                    re.MULTILINE)]
    if not estimates:
        raise CaptureError("no video frames were recorded")
    return statistics.median(estimates)


class WindowRecorder:
    """Records one window until it closes."""

    def __init__(self, ffmpeg, window, path):
        self.path, self.log_path = path, path.with_suffix(".log")
        graph = (f"gfxcapture=hwnd={window}:capture_cursor=0:max_framerate={FPS},"
                 "setpts='PTS+0*print(RTCTIME-T*1000000)',hwdownload,format=bgra,"
                 "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p")
        self.command = [ffmpeg, "-hide_banner", "-nostats", "-y", "-filter_complex", graph,
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "14", *_COLOUR,
                        str(path)]
        self.start = self._process = None

    def __enter__(self):
        with open(self.log_path, "wb") as log:
            try:
                self._process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=log,
                                                 stderr=log, creationflags=_NO_WINDOW)
            except OSError as e:
                raise CaptureError(f"cannot start FFmpeg: {e.strerror}") from e
        return self

    def __exit__(self, *exc):
        try:
            self._process.communicate(b"q", 15)
        except (OSError, subprocess.TimeoutExpired):
            self._process.kill()
            self._process.wait(10)

    @property
    def running(self):
        return self._process.poll() is None

    def check(self):
        if self._process.poll():
            log = self.log_path.read_text("utf-8", "replace")
            raise CaptureError(f"video recording stopped: {_last_line(log)}")

    def finish(self):
        """Works out `start`. FFmpeg's exit code is no guide here: it can report an error just
        because the window closed."""
        self.start = first_frame_time(self.log_path.read_text("utf-8", "replace")) + _wall_offset()


def export(ffmpeg, video, video_from, sound, sound_from, seconds, output):
    """Trims both recordings to the same moment and joins them."""
    _run([ffmpeg, "-hide_banner", "-nostats", "-y",
          "-ss", f"{video_from:.4f}", "-i", str(video), "-ss", f"{sound_from:.4f}",
          "-i", str(sound), "-t", f"{seconds:.4f}", "-map", "0:v", "-map", "1:a",
          "-vf", f"fps={FPS}:start_time=0", "-c:v", "libx264", "-preset", "fast", "-crf", "18",
          "-pix_fmt", "yuv420p", *_COLOUR, "-c:a", "aac", "-b:a", "192k",
          "-movflags", "+faststart", "-f", "mp4", str(output)], 60 + seconds * 20)
