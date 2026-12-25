"""Going to a window that is already there."""

from ghostcrawler.action_error import ActionError
from ghostcrawler.actions import SwitchAction
from ghostcrawler.sizing import give_size
from ghostcrawler.stopping import GuardedMouse
from ghostcrawler.working_window import WorkingWindow, bring_to_front


def switch(action: SwitchAction, working: WorkingWindow, mouse: GuardedMouse) -> None:
    """Make the one window that fits the Working window, in front."""
    app = working.find_app(action.app)
    windows = working.apps.windows(app)
    if not windows:
        raise ActionError(f"{app.name} has no window to switch to. Open it first")
    wanted = (action.title or "").casefold()
    fitting = [window for window in windows if wanted in window.title.casefold()]
    if len(fitting) != 1:
        problem = (
            f"Several windows of {app.name} fit. Give a part of the title that only one has:"
            if fitting
            else f'No window of {app.name} has "{action.title}" in its title. It has:'
        )
        titles = (window.title or "(no title)" for window in fitting or windows)
        raise ActionError("\n".join([problem, *titles]))
    bring_to_front(fitting[0], working.apps, mouse)
    give_size(action.size, fitting[0], working.apps, mouse)
    working.window = fitting[0]
