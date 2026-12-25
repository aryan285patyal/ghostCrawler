"""Keeps buttons from being pressed anywhere but in the Working window."""

from ghostcrawler.action_error import ActionError
from ghostcrawler.apps import AppsBackend, AppWindow
from ghostcrawler.geometry import Point
from ghostcrawler.stopping import GuardedMouse
from ghostcrawler.working_window import wait_until

SETTLE_S = 0.5
"""How long Windows gets to say that the window is there. For a moment after it has come to the front,
Windows can still name the one that it covers now."""


def check_press(at: Point, window: AppWindow, apps: AppsBackend, mouse: GuardedMouse) -> None:
    """Raise ActionError if at does not belong to the Working window, which is window.

    Its own dialogs and menus belong to it, but another window of the same App does not.
    Called with where the pointer is, just before a button goes down, and also with the target
    of a Move with a Hold before that. Never called without a Working window.
    """

    def is_window() -> bool:
        there = apps.at_point(at)
        return there is not None and there.window is not None and there.window.id == window.id

    if wait_until(is_window, SETTLE_S, mouse):
        return
    there = apps.at_point(at)
    if there is None:
        raise ActionError(f"Windows does not say what is at {at}, so nothing was pressed")
    if there.window is None or there.window.id != window.id:
        raise ActionError(
            f'At {at} is {there.name} and not the Working window "{window.title}", '
            "so nothing was pressed"
        )
