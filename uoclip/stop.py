"""Lets the window's Cancel button stop a job that is running in another thread."""
import threading

requested = threading.Event()


class Stopped(Exception):
    """The user cancelled. Not a failure, so nothing carries on after it."""


def check():
    if requested.is_set():
        raise Stopped("stopped")
