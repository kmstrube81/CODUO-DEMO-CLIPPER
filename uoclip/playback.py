"""Plays clips in the game: what recording and previewing have in common, and previewing."""
import contextlib
import itertools
import shutil
import tempfile
import threading
import time
from pathlib import Path

from .cutter import cut
from .errors import CutError, DemoError, GameError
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
    """Shows clips full screen, one after another in the same game. Space skips to the next one,
    which restarts the game; Escape or closing the game stops."""
    install, total = find_game(game), len(clips)
    done, go_on = 0, True
    while go_on and done < total:
        check_stop()
        first = clips[done]
        mod = sections[first.map - 1].mod       # the game cannot change it while running
        queue = list(itertools.takewhile(lambda c: sections[c.map - 1].mod == mod, clips[done:]))

        def showing(number, done=done):
            progress(done + number - 1, total)
            say(f"[{done + number}/{total}] previewing")

        try:
            with staged(source, sections[first.map - 1], install, first.start, first.end,
                        desktop_size(), preview=True) as (player, _, _):
                player.clips = len(queue)
                with _preparing(source, sections, install, player, queue), player:
                    shown, go_on = _show(player, [c.end - c.start for c in queue], showing)
        except OSError as e:
            raise GameError(f"cannot prepare the clip: {e}") from e
        done += shown
    if go_on:
        progress(total, total)


@contextlib.contextmanager
def _preparing(source, sections, install, player, queue):
    """Cuts the clips after the first in the background, while the game loads and plays.

    One that fails or is late just ends the queue: the game stops there, and preview() goes on
    from that clip with a new game, which reports any real problem.
    """
    finished = threading.Event()

    def work():
        with contextlib.suppress(CutError, DemoError, GameError, OSError):
            for number, clip in enumerate(queue[1:], 2):
                if finished.is_set():
                    return
                check_map(install, player.mod, sections[clip.map - 1].map)
                player.enqueue(number, lambda path, c=clip: cut(
                    source, path, c.start, c.end, c.map))

    thread = threading.Thread(target=work)
    thread.start()
    try:
        yield
    finally:
        finished.set()
        thread.join()


def _show(player, lengths, showing):
    """Follows the game through its queue. Returns (clips dealt with, whether to go on)."""
    key = None

    def over(reached):
        nonlocal key
        key = key or player.pressed()
        return key or reached or not player.running

    while True:
        number = player.clip
        showing(number)
        wait(player, lambda: over(player.started), LOAD_TIMEOUT, "start the clip")
        if player.started and not key:
            wait(player, lambda: over(player.ended or player.clip > number),
                 lengths[number - 1] + PAUSE_LIMIT, "finish the clip")
        if key:
            return number, key == SPACE
        if player.clip == number:
            return number, player.ended is not None


def _remove(folder):
    for _ in range(10):                     # Windows can hold files briefly after a process ends
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.3)
