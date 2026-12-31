"""Finds the installed game and checks it has what a demo needs. Reads only."""
import re
import zipfile
from pathlib import Path

from .errors import GameError

EXE = "CoDUOMP.exe"
_REGISTRY = (r"SOFTWARE\WOW6432Node\Activision\Call of Duty United Offensive",
             r"SOFTWARE\Activision\Call of Duty United Offensive")
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.\-]*")


def find_game(folder=None):
    """The game folder: the given one, or the one its installer registered."""
    if folder:
        if (Path(folder) / EXE).is_file():
            return Path(folder).resolve()
        raise GameError(f"{EXE} is not in {folder}")
    try:
        import winreg
    except ImportError:
        raise GameError("recording needs Windows") from None
    for key in _REGISTRY:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                path = Path(winreg.QueryValueEx(k, "InstallPath")[0])
        except OSError:
            continue
        if (path / EXE).is_file():
            return path
    raise GameError("United Offensive was not found; give its folder with --game")


def check_mod(game, mod):
    """Mod names come from the demo and go on the game's command line, so only plain ones pass."""
    if not mod:
        return
    parts = mod.replace("\\", "/").split("/")
    if len(mod) > 64 or not all(_NAME.fullmatch(p) and ".." not in p for p in parts):
        raise GameError("the demo names a mod with unsafe characters")
    if not (game / mod).is_dir():
        raise GameError(f"the mod {mod!r} is not installed in {game}")


def check_map(game, mod, name):
    if len(name) > 64 or not _NAME.fullmatch(name):
        raise GameError("the demo names a map with unsafe characters")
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
    raise GameError(f"the map {name!r} is not installed")
