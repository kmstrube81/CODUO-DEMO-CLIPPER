"""The window's remembered choices. Damaged or missing files just mean the defaults."""
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


def _videos():
    return str(Path.home() / "Videos" / "UO Clips")


@dataclass
class Settings:
    output: str = field(default_factory=_videos)
    game: str = ""              # empty = find it
    presets: list = field(default_factory=lambda: ["discord"])
    size: str = ""              # empty = largest that fits, in the desktop's shape
    discord_mb: float = 20
    feed_top: float = 5

    @staticmethod
    def file():
        return Path(os.environ.get("APPDATA") or Path.home()) / "uoclip" / "settings.json"

    @classmethod
    def load(cls):
        settings = cls()
        try:
            saved = json.loads(cls.file().read_text("utf-8"))
        except (OSError, ValueError):
            return settings
        if isinstance(saved, dict):
            for key, default in asdict(settings).items():
                value = saved.get(key)
                if isinstance(default, float | int):
                    good = type(value) in (int, float) and 0 <= value <= 10_000
                elif isinstance(default, list):
                    good = isinstance(value, list) and all(isinstance(x, str) for x in value)
                else:
                    good = isinstance(value, str)
                if good:
                    setattr(settings, key, value)
        return settings

    def save(self):
        try:
            self.file().parent.mkdir(parents=True, exist_ok=True)
            self.file().write_text(json.dumps(asdict(self), indent=1), "utf-8")
        except OSError:
            pass                # only means the choices are not remembered
