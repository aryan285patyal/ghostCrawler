"""Closing the Working window."""

from ghostcrawler.action_error import ActionError
from ghostcrawler.action_order import NOTHING_TO_CLOSE
from ghostcrawler.stopping import GuardedMouse
from ghostcrawler.working_window import WorkingWindow, wait_until

CLOSE_TIMEOUT_S = 5
"""How long a window gets to close. On a real PC it took about 0.02 seconds without a question."""


def close(working: WorkingWindow, mouse: GuardedMouse) -> None:
    """Ask the Working window to close, and return only once it has gone.

    One that stays is left as it is, with whatever it asks.
    """
    window = working.window
    if not window:
        raise ActionError(NOTHING_TO_CLOSE)
    apps = working.apps
    if not apps.is_showing(window):
        raise ActionError(f'The window "{window.title}" is not there any more')
    if apps.is_blocked(window):
        # Its X button would do nothing now, but being asked could close it, dialog and all.
        raise ActionError(
            f'The window "{window.title}" has a dialog open, which must be answered before it '
            "can close"
        )
    apps.ask_to_close(window)
    if not wait_until(lambda: not apps.is_showing(window), CLOSE_TIMEOUT_S, mouse):
        raise ActionError(
            f'The window "{window.title}" did not close within {CLOSE_TIMEOUT_S} seconds. The App '
            "may be asking something, such as whether to save changes. Nothing was answered or "
            "forced"
        )
    working.window = None
