"""Keeps the PC and its screen on during long jobs. Power settings are not changed."""
import contextlib
import ctypes

_CONTINUOUS, _SYSTEM, _DISPLAY = 0x80000000, 1, 2


@contextlib.contextmanager
def keep_awake():
    """Windows drops the request by itself if the program ends early."""
    try:
        request = ctypes.windll.kernel32.SetThreadExecutionState
    except AttributeError:                  # not Windows
        yield
        return
    request.argtypes, request.restype = (ctypes.c_uint,), ctypes.c_uint
    request(_CONTINUOUS | _SYSTEM | _DISPLAY)
    try:
        yield
    finally:
        request(_CONTINUOUS)
