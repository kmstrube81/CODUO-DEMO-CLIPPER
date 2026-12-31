"""Turns recordings into finished videos. Needs only FFmpeg, not the game or Windows."""
import contextlib
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .errors import CaptureError
from .ffmpeg import COLOUR, run

FPS = 60
LOUDNESS = -16                      # LUFS
CEILING, MAX_SQUEEZE = -3, 6        # dB: room for AAC to overshoot, and most limiting of peaks
AUDIO_RATE = 128_000
# Below this many bits per pixel a smaller picture looks better than a blocky one.
MIN_BITS = 0.06
VERTICAL = 1080, 1920
# The kill feed, as fractions of the game picture: up to four lines, newest at the bottom.
FEED_WIDTH, FEED_BOTTOM, FEED_LINE, FEED_LINES = 0.42, 0.756, 0.025, 4
FEED_SECONDS = 5.4


@dataclass
class Video:
    path: Path
    seconds: float
    width: int
    height: int


def probe(ffmpeg, path):
    text = run([ffmpeg, "-hide_banner", "-i", str(path)], 30, may_fail=True)
    length = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    size = re.search(r"Video: .*?\b(\d{2,5})x(\d{2,5})\b", text)
    if not length or not size:
        raise CaptureError(f"{path} is not a usable video")
    hours, minutes, seconds = length.groups()
    return Video(Path(path), int(hours) * 3600 + int(minutes) * 60 + float(seconds),
                 int(size[1]), int(size[2]))


@contextlib.contextmanager
def finished_file(output):
    """Gives a temporary name, and moves it into place only if everything worked."""
    part = output.with_name(output.name + ".part")
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        yield part
        os.replace(part, output)
    except OSError as e:
        raise CaptureError(f"cannot save {output}: {e.strerror}") from e
    finally:
        part.unlink(missing_ok=True)


def _command(ffmpeg, *args):
    return [ffmpeg, "-hide_banner", "-nostats", "-y", *args]


def _limit(seconds):
    return 60 + seconds * 20


def boost(measured):
    """Decibels that bring a recording to the usual loudness for online video."""
    level = re.search(r"^\s+I:\s+(-?[\d.]+) LUFS", measured, re.MULTILINE)
    peak = re.search(r"^\s+Peak:\s+(-?[\d.]+) dBFS", measured, re.MULTILINE)
    if not level or not peak or float(level[1]) < -69:
        return 0.0                  # silent
    return min(LOUDNESS - float(level[1]), CEILING + MAX_SQUEEZE - float(peak[1]))


def save_master(ffmpeg, video, video_from, sound, sound_from, seconds, output):
    """Trims picture and sound to the same moment, evens out the volume and joins them."""
    trim = ["-ss", f"{sound_from:.4f}", "-t", f"{seconds:.4f}", "-i", str(sound)]
    measured = run(_command(ffmpeg, *trim, "-af", "ebur128=framelog=quiet:peak=sample", "-f", "null", "-"),
                   _limit(seconds))
    with finished_file(output) as part:
        run(_command(
            ffmpeg, "-ss", f"{video_from:.4f}", "-i", str(video), *trim,
            "-t", f"{seconds:.4f}", "-map", "0:v", "-map", "1:a",
            "-vf", f"fps={FPS}:start_time=0",
            "-af", f"volume={boost(measured):.2f}dB,"
                   f"alimiter=limit={10 ** (CEILING / 20):.3f}:level=0:latency=1",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", *COLOUR,
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-f", "mp4", str(part)),
            _limit(seconds))


def fit_bitrate(video, limit_bytes):
    """(video bits per second, height) that keep a video under a size."""
    rate = int(limit_bytes * 8 * 0.96 / video.seconds) - AUDIO_RATE
    if rate < 100_000:
        raise CaptureError(f"{video.seconds:.0f} seconds cannot fit in "
                           f"{limit_bytes / 1e6:.0f} MB; raise discord_mb")
    pixels = rate / (MIN_BITS * FPS)
    height = min(video.height, int((pixels * video.height / video.width) ** 0.5))
    return rate, max(height, 240) // 2 * 2


def discord(ffmpeg, master, output, kills, settings):
    """The master itself if it is small enough, otherwise re-encoded to fit."""
    limit = int(settings["discord_mb"] * 1_000_000)
    with finished_file(output) as part:
        if master.path.stat().st_size <= limit:
            run(_command(ffmpeg, "-i", str(master.path), "-c", "copy", "-movflags", "+faststart",
                         "-f", "mp4", str(part)), 60)
            return
        rate, height = fit_bitrate(master, limit)
        with tempfile.TemporaryDirectory(prefix="uoclip-") as work:
            for _ in range(3):
                video = ["-i", str(master.path), "-vf", f"scale=-2:{height}:flags=lanczos",
                         "-c:v", "libx264", "-preset", "medium", "-b:v", str(rate),
                         "-maxrate", str(rate * 2), "-bufsize", str(rate * 4), *COLOUR,
                         "-passlogfile", str(Path(work) / "pass")]
                run(_command(ffmpeg, *video, "-pass", "1", "-an", "-f", "null", "-"),
                    _limit(master.seconds))
                run(_command(ffmpeg, *video, "-pass", "2", "-c:a", "aac", "-b:a",
                             str(AUDIO_RATE), "-movflags", "+faststart", "-f", "mp4", str(part)),
                    _limit(master.seconds))
                size = part.stat().st_size
                if size <= limit:
                    return
                rate = int(rate * limit / size * 0.95)
        raise CaptureError(f"could not get the video under {settings['discord_mb']:g} MB")


def _vertical(ffmpeg, master, output, graph, settings):
    with finished_file(output) as part:
        run(_command(ffmpeg, "-i", str(master.path), "-filter_complex", graph,
                     "-map", "[out]", "-map", "0:a", "-r", f"{settings['instagram_fps']:g}",
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-maxrate", "15M",
                     "-bufsize", "30M", "-pix_fmt", "yuv420p", *COLOUR, "-c:a", "aac",
                     "-b:a", "192k", "-movflags", "+faststart", "-f", "mp4", str(part)),
            _limit(master.seconds))


def instagram(ffmpeg, master, output, kills, settings):
    """The whole picture, over a blurred copy that fills the screen."""
    width, height = VERTICAL
    small = f"{width // 4}:{height // 4}"
    _vertical(ffmpeg, master, output, (
        f"[0:v]fps={settings['instagram_fps']:g},split[a][b];"
        f"[a]scale={small}:force_original_aspect_ratio=increase,crop={small},gblur=sigma=10,"
        f"scale={width}:{height},eq=brightness=-0.08[back];"
        f"[b]scale={width}:-2:flags=lanczos[front];"
        "[back][front]overlay=0:(H-h)/2,setsar=1[out]"), settings)


def feed_periods(kills, seconds):
    """(start, end, lines): how many kill feed lines show when. Kills are times in the video."""
    shown = [(max(t, 0.0), min(t + FEED_SECONDS, seconds)) for t in kills
             if t + FEED_SECONDS > 0 and t < seconds]
    edges = sorted({x for span in shown for x in span})
    periods = []
    for start, end in zip(edges, edges[1:]):
        lines = min(sum(a <= start < b for a, b in shown), FEED_LINES)
        if not lines:
            continue
        if periods and periods[-1][1:] == (start, lines):
            periods[-1] = periods[-1][0], end, lines
        else:
            periods.append((start, end, lines))
    return periods


def instagram_crop(ffmpeg, master, output, kills, settings):
    """The middle of the picture filling the screen, with the kill feed on top."""
    width, height = VERTICAL
    top = round(height * min(settings["feed_top"], 80) / 100)
    periods = feed_periods(kills, master.seconds)
    counts = sorted({lines for _, _, lines in periods})
    names = "".join(f"[f{n}]" for n in counts)
    graph = [f"[0:v]fps={settings['instagram_fps']:g},split={len(counts) + 1}[m]{names}",
             f"[m]crop=trunc(ih*{width}/{height}/2)*2:ih,scale={width}:{height}:flags=lanczos"
             "[v0]"]
    for i, n in enumerate(counts):
        tall = FEED_LINE * n + 0.013
        when = "+".join(f"gte(t,{a:.3f})*lt(t,{b:.3f})" for a, b, lines in periods if lines == n)
        graph.append(f"[f{n}]crop=iw*{FEED_WIDTH}:ih*{tall:.4f}:0:ih*{FEED_BOTTOM - tall:.4f},"
                     f"scale={width}:-2:flags=lanczos,eq=brightness=-0.06[g{n}]")
        graph.append(f"[v{i}][g{n}]overlay=0:{top}:enable='{when}'[v{i + 1}]")
    graph.append(f"[v{len(counts)}]setsar=1[out]")
    _vertical(ffmpeg, master, output, ";".join(graph), settings)


PRESETS = {"discord": discord, "instagram": instagram, "instagram-crop": instagram_crop}
