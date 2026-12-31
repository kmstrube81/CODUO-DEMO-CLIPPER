"""Records the game window with FFmpeg."""
import ctypes
import re
import statistics
import subprocess
import time

from .errors import CaptureError
from .ffmpeg import COLOUR, NO_WINDOW, last_line

FPS = 60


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
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "14", *COLOUR,
                        str(path)]
        self.start = self._process = None

    def __enter__(self):
        with open(self.log_path, "wb") as log:
            try:
                self._process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=log,
                                                 stderr=log, creationflags=NO_WINDOW)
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
            raise CaptureError(f"video recording stopped: {last_line(log)}")

    def finish(self):
        """Works out `start`. FFmpeg's exit code is no guide here: it can report an error just
        because the window closed."""
        self.start = first_frame_time(self.log_path.read_text("utf-8", "replace")) + _wall_offset()
