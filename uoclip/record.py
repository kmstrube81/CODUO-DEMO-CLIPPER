"""Records part of a demo: cut, play, capture, trim."""
import os
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .audio import SoundRecorder
from .capture import WindowRecorder, export, find_ffmpeg
from .cutter import cut
from .demo import Demo
from .errors import CaptureError, GameError
from .game import Game, desktop_size, fit_size
from .install import check_map, check_mod, find_game

LOAD_TIMEOUT, END_TIMEOUT = 90, 20
TRIM = 0.2                      # the first frames are still settling
FREE_SPACE = 1 << 30
# The game plays sounds this long after drawing them (measured from muzzle flashes; the
# recorder's own delays cancel out).
SOUND_DELAY = 0.095


@dataclass
class Recording:
    path: Path
    seconds: float
    size: tuple
    silent: bool


def record(source, output, start, end, map_number=1, *, game=None, ffmpeg=None, size=None,
           overwrite=False, say=lambda text: None):
    output = Path(output)
    if output.exists() and not overwrite:
        raise CaptureError(f"{output} already exists; use --force to replace it")
    section = Demo(source).maps()[map_number - 1]
    install, ffmpeg = find_game(game), find_ffmpeg(ffmpeg)
    check_mod(install, section.mod)
    check_map(install, section.mod, section.map)
    size = fit_size(desktop_size(), size)
    if shutil.disk_usage(tempfile.gettempdir()).free < FREE_SPACE:
        raise CaptureError("less than 1 GB of disk space is free")
    work = Path(tempfile.mkdtemp(prefix="uoclip-"))
    part = output.with_name(output.name + ".part")
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        player = Game(install, section.mod, work / "home", size)
        player.clip_path.parent.mkdir(parents=True)
        seconds = cut(source, player.clip_path, start, end, map_number).seconds
        say(f"Playing {seconds:.0f} seconds in the game")
        video, sound = _play(player, ffmpeg, work, seconds)
        length = seconds - 2 * TRIM
        begin = player.started + TRIM
        say("Saving the video")
        export(ffmpeg, video.path, begin - video.start, sound.path, begin - sound.start + SOUND_DELAY,
               length, part)
        os.replace(part, output)
        return Recording(output, length, size, sound.peak < 50)
    except OSError as e:
        raise CaptureError(f"cannot save the recording: {e}") from e
    finally:
        part.unlink(missing_ok=True)
        _remove(work)


def _play(player, ffmpeg, work, seconds):
    with player, SoundRecorder(player.process.pid, work / "sound.wav") as sound:
        _wait(player, lambda: player.window, LOAD_TIMEOUT, "open its window")
        with WindowRecorder(ffmpeg, player.window, work / "video.mkv") as video:
            stopped = None

            def recording():
                nonlocal stopped
                sound.check()
                if player.ended is None:
                    video.check()
                if not video.running:       # normal for a moment, as the game closes
                    stopped = stopped or time.perf_counter()
                    if time.perf_counter() - stopped > 3:
                        raise CaptureError("video recording stopped early")

            _wait(player, lambda: player.started, LOAD_TIMEOUT, "start the clip", recording)
            _wait(player, lambda: player.ended, seconds + END_TIMEOUT, "finish the clip",
                  recording)
        _wait(player, lambda: not player.running, END_TIMEOUT, "close")
    video.finish()
    sound.check()
    if sound.start is None:
        raise CaptureError("no sound was recorded")
    played = player.ended - player.started
    if abs(played - seconds) > 1:
        raise GameError(f"the clip should last {seconds:.1f} seconds but played for {played:.1f}")
    return video, sound


def _wait(player, done, timeout, what, check=lambda: None):
    deadline = time.perf_counter() + timeout
    while True:
        running = player.running            # read first, so the last log lines are not missed
        player.poll()
        if done():
            return
        if not running:
            raise GameError(f"the game closed before it could {what}")
        check()
        if time.perf_counter() > deadline:
            raise GameError(f"the game took too long to {what}, so it was closed")
        time.sleep(0.01)


def _remove(folder):
    for _ in range(10):                     # Windows can hold files briefly after a process ends
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.3)
