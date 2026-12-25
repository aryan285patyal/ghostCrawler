"""Finds the mistakes in a list of Actions that can be found before any of it is carried out."""

from collections.abc import Sequence

from ghostcrawler.action_error import ActionError, RefusedAction
from ghostcrawler.action_order import check_order
from ghostcrawler.actions import Action, OpenAction, SwitchAction
from ghostcrawler.browser_profiles import find_profile
from ghostcrawler.open_with import require_file
from ghostcrawler.window_point import check_window_points
from ghostcrawler.working_window import WorkingWindow


def check_list(actions: Sequence[Action], working: WorkingWindow) -> None:
    """Raise RefusedAction for the first mistake. Targets are checked by `check_targets`.

    What needs nothing from this PC comes first, so that it is found even if Windows refuses to
    list the Apps, which raises OSError.
    """
    check_order(actions)
    check_window_points(actions)
    _check_files(actions)
    for number, action in enumerate(actions, start=1):
        if isinstance(action, OpenAction | SwitchAction):
            field = "app"
            try:
                app = working.find_app(action.app)
                if isinstance(action, OpenAction) and action.profile is not None:
                    field = "profile"
                    find_profile(action.profile, app, working.apps)
            except ActionError as problem:
                raise RefusedAction(number, f"{field}: {problem}") from problem


def _check_files(actions: Sequence[Action]) -> None:
    """Before the Apps are listed, because it does not need them."""
    for number, action in enumerate(actions, start=1):
        if isinstance(action, OpenAction) and action.with_ is not None:
            try:
                require_file(action.with_)
            except ActionError as problem:
                raise RefusedAction(number, f"with: {problem}") from problem
