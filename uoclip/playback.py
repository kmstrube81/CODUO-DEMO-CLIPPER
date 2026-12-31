"""Plays clips in the game: what recording and previewing have in common, and previewing."""
import contextlib
import shutil
import tempfile
import time
from pathlib import Path

from .cutter import cut
from .errors import GameError
from .game import SPACE, Game, desktop_size
from .install import check_map, check_mod, find_game, quiet_hints
from .stop import check as check_stop

LOAD_TIMEOUT, END_TIMEOUT = 90, 20
PAUSE_LIMIT = 600               # a previewed clip can be paused, but not forever


@contextlib.contextmanager
def staged(source, section, install, start, end, size, preview=False):
    """Cuts a clip into a temporary home for the game. Gives (game, seconds, folder)."""
    check_mod(install, section.mod)
    check_map(install, section.mod, section.map)
    work = Path(tempfile.mkdtemp(prefix="uoclip-"))
    try:
        player = Game(install, section.mod, work / "home", size, preview)
        player.clip_path.parent.mkdir(parents=True)
        if hints := quiet_hints(install, section.mod):
            path = player.folder / hints[0]
            path.parent.mkdir(parents=True)
            path.write_bytes(hints[1])
        seconds = cut(source, player.clip_path, start, end, section.number).seconds
        yield player, seconds, work
    finally:
        _remove(work)


def wait(player, done, timeout, what, check=lambda: None):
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


def preview(source, sections, clips, game=None, say=print, progress=lambda done, total: None):
    """Shows clips full screen, one after another. Space skips to the next one; Escape or
    closing the game stops."""
    install = find_game(game)
    for i, clip in enumerate(clips):
        check_stop()
        progress(i, len(clips))
        say(f"[{i + 1}/{len(clips)}] previewing")
        try:
            with staged(source, sections[clip.map - 1], install, clip.start, clip.end,
                        desktop_size(), preview=True) as (player, seconds, _), player:
                if not _show(player, seconds):
                    return
        except OSError as e:
            raise GameError(f"cannot prepare the clip: {e}") from e
    progress(len(clips), len(clips))


def _show(player, seconds):
    """Plays one clip. Returns whether to go on to the next."""
    key = None

    def over(reached):
        nonlocal key
        key = key or player.pressed()
        return key or reached or not player.running

    wait(player, lambda: over(player.started), LOAD_TIMEOUT, "start the clip")
    if player.started and not key:
        wait(player, lambda: over(player.ended), seconds + PAUSE_LIMIT, "finish the clip")
    return key == SPACE or key is None and player.ended is not None


def _remove(folder):
    for _ in range(10):                     # Windows can hold files briefly after a process ends
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.3)
