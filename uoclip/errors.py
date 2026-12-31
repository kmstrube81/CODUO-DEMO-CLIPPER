class DemoError(Exception):
    """The demo is damaged, unsupported, or cannot be used as asked."""


class ConfigError(Exception):
    """The settings file is missing or invalid."""


class CutError(Exception):
    """A clip could not be written or did not match its source."""
