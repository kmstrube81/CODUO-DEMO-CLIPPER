"""Finds the installed game and checks it has what a demo needs. Reads only."""
import re
import zipfile
from pathlib import Path

from .errors import NotReadyError

EXE = "CoDUOMP.exe"
_REGISTRY = (r"SOFTWARE\WOW6432Node\Activision\Call of Duty United Offensive",
             r"SOFTWARE\Activision\Call of Duty United Offensive")
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.\-]*")


def find_game(folder=None):
    """The game folder: the given one, or the one its installer registered."""
    if folder:
        if (Path(folder) / EXE).is_file():
            return Path(folder).resolve()
        raise NotReadyError(f"{EXE} is not in {folder}")
    try:
        import winreg
    except ImportError:
        raise NotReadyError("recording needs Windows") from None
    for key in _REGISTRY:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                path = Path(winreg.QueryValueEx(k, "InstallPath")[0])
        except OSError:
            continue
        if (path / EXE).is_file():
            return path
    raise NotReadyError("United Offensive was not found; give its folder with --game")


def check_mod(game, mod):
    """Mod names come from the demo and go on the game's command line, so only plain ones pass."""
    if not mod:
        return
    parts = mod.replace("\\", "/").split("/")
    if len(mod) > 64 or not all(_NAME.fullmatch(p) and ".." not in p for p in parts):
        raise NotReadyError("the demo names a mod with unsafe characters")
    if not (game / mod).is_dir():
        raise NotReadyError(f"the mod {mod!r} is not installed in {game}")


def check_map(game, mod, name):
    if len(name) > 64 or not _NAME.fullmatch(name):
        raise NotReadyError("the demo names a map with unsafe characters")
    wanted = f"maps/mp/{name}.bsp".lower()
    for folder in filter(None, (mod, "uo", "main")):
        if (game / folder / wanted).is_file():
            return
        for pak in sorted((game / folder).glob("*.pk3")):
            try:
                with zipfile.ZipFile(pak) as z:
                    if any(n.lower() == wanted for n in z.namelist()):
                        return
            except (OSError, zipfile.BadZipFile):
                continue
    raise NotReadyError(f"the map {name!r} is not installed")


def quiet_hints(game, mod):
    """(path, content) of a game text file without the spectator key hints, or None.

    Placed in the game's temporary home, it is used instead of the installed one.
    """
    try:
        language = (game / "localization.txt").read_text("latin1").split()[0].lower()
    except (OSError, IndexError):
        return None
    if not _NAME.fullmatch(language):
        return None
    path = f"localizedstrings/{language}/cgame.str"
    text = _read_game_file(game, mod, path)
    if text is None:
        return None
    return path, _HINT.sub(lambda m: m[1] + b'" "', text)


_HINT = re.compile(rb'(REFERENCE\s+(?:FOLLOWNEXTPLAYER|FOLLOWPREVIOUSPLAYER|FOLLOWSTOP|'
                   rb'STANCEHINT_\w+)\s+LANG_\w+\s+)"[^"\r\n]*"')
_MAX_TEXT = 1 << 20


def _read_game_file(game, mod, wanted):
    for folder in filter(None, (mod, "uo", "main")):
        try:
            return (game / folder / wanted).read_bytes()
        except OSError:
            pass
        paks = sorted((game / folder).glob("*.pk3"), key=lambda p: p.name.lower(), reverse=True)
        for pak in paks:
            try:
                with zipfile.ZipFile(pak) as z:
                    for entry in z.infolist():
                        if entry.filename.lower() == wanted and entry.file_size <= _MAX_TEXT:
                            return z.read(entry)
            except (OSError, zipfile.BadZipFile, RuntimeError):
                continue
    return None
