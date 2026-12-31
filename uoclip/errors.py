class DemoError(Exception):
    """The demo is damaged, unsupported, or cannot be used as asked."""


class ConfigError(Exception):
    """The settings file is missing or invalid."""


class CutError(Exception):
    """A clip could not be written or did not match its source."""


class GameError(Exception):
    """The game is missing something, or did not play the clip."""


class CaptureError(Exception):
    """The video or sound could not be recorded."""
