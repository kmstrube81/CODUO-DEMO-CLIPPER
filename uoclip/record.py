"""Records part of a demo: cut, play, capture, trim."""
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .audio import SoundRecorder
from .capture import WindowRecorder
from .errors import CaptureError, GameError, NotReadyError
from .export import save_master
from .ffmpeg import find_ffmpeg
from .game import desktop_size, fit_size
from .install import find_game
from .playback import END_TIMEOUT, LOAD_TIMEOUT, staged, wait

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
        needed = FREE_SPACE + (end - start) * SPACE_PER_SECOND
        if shutil.disk_usage(tempfile.gettempdir()).free < needed:
            raise NotReadyError(f"recording this needs {needed / 1e9:.1f} GB of free disk space")
        try:
            with staged(self.source, section, self.install, start, end,
                        self.size) as (player, seconds, work):
                say(f"  playing {seconds:.0f} seconds in the game")
                video, sound = _play(player, self.ffmpeg, work, seconds)
                if sound.peak < 50:
                    say("  note: it is silent. Is the game's volume turned down?")
                begin = player.started + TRIM
                save_master(self.ffmpeg, video.path, begin - video.start, sound.path,
                            begin - sound.start + SOUND_DELAY, seconds - 2 * TRIM, output)
        except OSError as e:
            raise CaptureError(f"cannot save the recording: {e}") from e


def recorder(source, sections, game=None, ffmpeg=None, size=None):
    return Recorder(source, sections, find_game(game), find_ffmpeg(ffmpeg),
                    fit_size(desktop_size(), size))


def _play(player, ffmpeg, work, seconds):
    with player, SoundRecorder(player.process.pid, work / "sound.wav") as sound:
        wait(player, lambda: player.window, LOAD_TIMEOUT, "open its window")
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

            wait(player, lambda: player.started, LOAD_TIMEOUT, "start the clip", recording)
            wait(player, lambda: player.ended, seconds + END_TIMEOUT, "finish the clip",
                  recording)
        wait(player, lambda: not player.running, END_TIMEOUT, "close")
    video.finish()
    sound.check()
    if sound.start is None:
        raise CaptureError("no sound was recorded")
    played = player.ended - player.started
    if abs(played - seconds) > 1:
        raise GameError(f"the clip should last {seconds:.1f} seconds but played for {played:.1f}")
    return video, sound
