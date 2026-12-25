"""Finds the mistakes in a list of Actions that can be found before any of it is carried out."""

from collections.abc import Sequence

from ghostcrawler.action_error import ActionError, RefusedAction
from ghostcrawler.action_order import check_order
from ghostcrawler.actions import Action, OpenAction, SwitchAction
from ghostcrawler.window_point import check_window_points
from ghostcrawler.working_window import WorkingWindow


def check_list(actions: Sequence[Action], working: WorkingWindow) -> None:
    """Raise RefusedAction for the first mistake. Targets are checked by `check_targets`.

    What needs nothing from this PC comes first, so that it is found even if Windows refuses to
    list the Apps, which raises OSError.
    """
    check_order(actions)
    check_window_points(actions)
    for number, action in enumerate(actions, start=1):
        if isinstance(action, OpenAction | SwitchAction):
            try:
                working.find_app(action.app)
            except ActionError as problem:
                raise RefusedAction(number, f"app: {problem}") from problem
