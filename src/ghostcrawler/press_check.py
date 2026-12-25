"""Keeps buttons from being pressed anywhere but in the Working window."""

from ghostcrawler.apps import AppsBackend, AppWindow
from ghostcrawler.geometry import Point


def check_press(at: Point, window: AppWindow, apps: AppsBackend) -> None:
    """Raise ActionError if at does not belong to the Working window, which is window.

    Called with where the pointer is, just before a button goes down, and also with the target
    of a Move with a Hold before that. Never called without a Working window.
    A place for #85. Nothing is refused yet.
    """
