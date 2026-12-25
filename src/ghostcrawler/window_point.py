"""Points that are measured from the Working window."""

from collections.abc import Sequence

from ghostcrawler.actions import Action, ClickAction, HoldAction, MoveAction, TypeAction
from ghostcrawler.working_window import WorkingWindow


def check_window_points(actions: Sequence[Action]) -> None:
    """Raise RefusedAction if a point is measured from a window and there cannot be one.

    A place for #86. No point is measured from a window yet.
    """


def desktop_action[A: (MoveAction | ClickAction | HoldAction | TypeAction)](
    action: A, working: WorkingWindow
) -> A:
    """The Action with its point as one on the desktop. Raises ActionError if it has none there.

    Called once the Working window is in front, if there is one, and before anything moves.
    A place for #86. Every point is one on the desktop yet, so this gives the Action itself.
    """
    return action
