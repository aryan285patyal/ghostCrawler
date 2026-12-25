"""Points that are measured from the Working window."""

from collections.abc import Sequence

from ghostcrawler.action_error import ActionError, RefusedAction
from ghostcrawler.actions import (
    Action,
    ClickAction,
    HoldAction,
    MoveAction,
    OpenAction,
    SwitchAction,
    TypeAction,
    point_in_window,
)
from ghostcrawler.geometry import Area
from ghostcrawler.working_window import WorkingWindow


def check_window_points(actions: Sequence[Action]) -> None:
    """Raise RefusedAction if a point is measured from a window and there cannot be one."""
    for number, action in enumerate(actions, start=1):
        if isinstance(action, OpenAction | SwitchAction):
            return  # A window that is closed later is for `check_order` to notice.
        if point_in_window(action):
            raise RefusedAction(number, "from: No Open or Switch comes before it")


def desktop_action(
    action: MoveAction | ClickAction | HoldAction | TypeAction, working: WorkingWindow
) -> MoveAction | ClickAction | HoldAction | TypeAction:
    """The Action with its point as one on the desktop. Raises ActionError if it has none there.

    Called once the Working window is in front, if there is one, and before anything moves.
    Whether the point is on a monitor is checked later, as for every other.
    """
    point = point_in_window(action)
    if point is None:
        return action
    if not working.window:
        raise ActionError("There is no Working window to measure from")
    area = working.apps.visible_area(working.window)
    if point not in Area(0, 0, area.width, area.height):
        raise ActionError(
            f'{point} is outside the window "{working.window.title}", '
            f"which is {area.width} by {area.height} pixels"
        )
    return action.model_copy(
        update={"from_": None, "x": area.left + point.x, "y": area.top + point.y}
    )
