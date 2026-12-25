"""Going to a window that is already there."""

from ghostcrawler.action_error import ActionError
from ghostcrawler.actions import SwitchAction
from ghostcrawler.apps import App, AppsBackend, AppWindow
from ghostcrawler.sizing import give_size
from ghostcrawler.stopping import GuardedMouse
from ghostcrawler.working_window import WorkingWindow, bring_to_front


def switch(action: SwitchAction, working: WorkingWindow, mouse: GuardedMouse) -> None:
    """Make the one window that fits the Working window, in front."""
    window = find_window(working.find_app(action.app), action.title, working.apps)
    bring_to_front(window, working.apps, mouse)
    give_size(action.size, window, working.apps, mouse)
    working.window = window


def find_window(app: App, title: str | None, apps: AppsBackend) -> AppWindow:
    """The App's one window with this in its title. Raises ActionError if there is not one."""
    windows = apps.windows(app)
    if not windows:
        raise ActionError(f"{app.name} has no window to switch to. Open it first")
    wanted = (title or "").casefold()
    fitting = [window for window in windows if wanted in window.title.casefold()]
    if len(fitting) != 1:
        problem = (
            f"Several windows of {app.name} fit. Give a part of the title that only one has:"
            if fitting
            else f'No window of {app.name} has "{title}" in its title. It has:'
        )
        titles = (window.title or "(no title)" for window in fitting or windows)
        raise ActionError("\n".join([problem, *titles]))
    return fitting[0]
