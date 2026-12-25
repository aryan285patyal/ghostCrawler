"""Keeps buttons from being pressed anywhere but in the Working window."""

from ghostcrawler.action_error import ActionError
from ghostcrawler.apps import AppsBackend, AppWindow
from ghostcrawler.geometry import Point


def check_press(at: Point, window: AppWindow, apps: AppsBackend) -> None:
    """Raise ActionError if at does not belong to the Working window, which is window.

    Its own dialogs and menus belong to it, but another window of the same App does not.
    Called with where the pointer is, just before a button goes down, and also with the target
    of a Move with a Hold before that. Never called without a Working window.
    """
    there = apps.at_point(at)
    if there is None:
        raise ActionError(f"Windows does not say what is at {at}, so nothing was pressed")
    if there.window is None or there.window.id != window.id:
        raise ActionError(
            f'At {at} is {there.name} and not the Working window "{window.title}", '
            "so nothing was pressed"
        )
