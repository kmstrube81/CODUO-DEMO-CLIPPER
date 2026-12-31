"""Records part of a demo: cut, play, capture, trim."""
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .audio import SoundRecorder
from .capture import WindowRecorder
from .cutter import cut
from .errors import CaptureError, GameError, NotReadyError
from .export import save_master
from .ffmpeg import find_ffmpeg
from .game import Game, desktop_size, fit_size
from .install import check_map, check_mod, find_game, quiet_hints
from .stop import check as check_stop

LOAD_TIMEOUT, END_TIMEOUT = 90, 20
TRIM = 0.2                      # the first frames are still settling
FREE_SPACE, SPACE_PER_SECOND = 1 << 30, 10_000_000
# The game plays sounds this long after drawing them (measured from muzzle flashes; the
# recorder's own delays cancel out).
SOUND_DELAY = 0.095


@dataclass
class Recorder:
    """Records clips from one demo with the same settings."""
    source: str
    sections: list              # the demo's maps
    install: Path
    ffmpeg: str
    size: tuple

    def record(self, map_number, start, end, output, say=lambda text: None):
        section = self.sections[map_number - 1]
        check_mod(self.install, section.mod)
        check_map(self.install, section.mod, section.map)
        needed = FREE_SPACE + (end - start) * SPACE_PER_SECOND
        if shutil.disk_usage(tempfile.gettempdir()).free < needed:
            raise NotReadyError(f"recording this needs {needed / 1e9:.1f} GB of free disk space")
        work = Path(tempfile.mkdtemp(prefix="uoclip-"))
        try:
            player = Game(self.install, section.mod, work / "home", self.size)
            player.clip_path.parent.mkdir(parents=True)
            if hints := quiet_hints(self.install, section.mod):
                path = player.folder / hints[0]
                path.parent.mkdir(parents=True)
                path.write_bytes(hints[1])
            seconds = cut(self.source, player.clip_path, start, end, map_number).seconds
            say(f"  playing {seconds:.0f} seconds in the game")
            video, sound = _play(player, self.ffmpeg, work, seconds)
            if sound.peak < 50:
                say("  note: it is silent. Is the game's volume turned down?")
            begin = player.started + TRIM
            save_master(self.ffmpeg, video.path, begin - video.start, sound.path,
                        begin - sound.start + SOUND_DELAY, seconds - 2 * TRIM, output)
        except OSError as e:
            raise CaptureError(f"cannot save the recording: {e}") from e
        finally:
            _remove(work)


def recorder(source, sections, game=None, ffmpeg=None, size=None):
    return Recorder(source, sections, find_game(game), find_ffmpeg(ffmpeg),
                    fit_size(desktop_size(), size))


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
        check_stop()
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
