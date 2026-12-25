"""Which orders of Actions are impossible."""

from collections.abc import Sequence

from ghostcrawler.action_error import RefusedAction
from ghostcrawler.actions import Action, CloseAction

GIVES_A_WINDOW = ("switch",)
"""The types of Action after which there is a Working window. #83 adds "open"."""


def check_order(actions: Sequence[Action]) -> None:
    """Raise RefusedAction for a Close without a window, or if one is not followed by an Action
    that gives another. What follows would land on whatever was behind the closed window."""
    has_window = closed = False
    for number, action in enumerate(actions, start=1):
        if action.type in GIVES_A_WINDOW:
            has_window, closed = True, False
        elif closed:
            raise RefusedAction(
                number, "The window has just been closed. An Open or Switch must come first"
            )
        elif isinstance(action, CloseAction):
            if not has_window:
                raise RefusedAction(
                    number, "There is no window to close. An Open or Switch must come first"
                )
            closed = True
