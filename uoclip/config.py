"""Moment settings: built-in defaults, optionally changed by a TOML file."""
import math
import tomllib
from importlib.resources import files

from .errors import ConfigError

FILENAME = "uoclip.toml"


def default_text():
    return (files(__package__) / "data" / "moments.toml").read_text("utf-8")


def load(path=None):
    config = tomllib.loads(default_text())
    if path is None:
        return config
    try:
        with open(path, "rb") as f:
            changes = tomllib.load(f)
    except OSError as e:
        raise ConfigError(f"cannot read settings: {e.strerror}") from e
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ConfigError(f"settings file is not valid: {e}") from e
    for section, values in changes.items():
        if section not in config or not isinstance(values, dict):
            raise ConfigError(f"unknown settings section [{section}]")
        for key, value in values.items():
            if key not in config[section]:
                raise ConfigError(f"unknown setting {key} in [{section}]")
            if isinstance(config[section][key], list):
                good = isinstance(value, list) and all(isinstance(v, str) for v in value)
            else:
                good = type(value) in (int, float) and math.isfinite(value) and value >= 0
            if not good:
                raise ConfigError(f"setting {key} in [{section}] has the wrong kind of value")
            config[section][key] = value
    return config
