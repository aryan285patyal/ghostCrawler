"""The Working window of a run, and keeping it in front."""

import math
from collections.abc import Callable, Sequence

from ghostcrawler.action_error import ActionError
from ghostcrawler.app_names import AppNameError, find_app
from ghostcrawler.apps import App, AppsBackend, AppWindow, real_apps
from ghostcrawler.open_with import Hidden, OTHER_ADDRESSES
from ghostcrawler.settings import AppsSettings
from ghostcrawler.stopping import GuardedMouse

FRONT_TIMEOUT_S = 0.7
"""How long a window gets to come to the front. On a real PC it took about 0.02 seconds."""
RESTORE_TIMEOUT_S = 1
POLL_S = 0.01


class WorkingWindow:
    """Which window the Actions of one run are meant for. There is none at first."""

    def __init__(
        self, apps: AppsBackend | None = None, settings: AppsSettings = AppsSettings()
    ) -> None:
        self._apps = apps
        self.settings = settings
        self._known: Sequence[App] | None = None
        self.window: AppWindow | None = None
        """Set by an Open or Switch, and None again after a Close."""
        self.hidden: list[Hidden] = []
        """What Apps were given to open, which the titles of their windows can have in them."""

    @property
    def apps(self) -> AppsBackend:
        """The real one unless given another. Asked for late, as most runs never need it."""
        if self._apps is None:
            self._apps = real_apps()
        return self._apps

    def to_show(self, message: str) -> str:
        """A message for the user, without what may be a sign-in code in a window's title."""
        for each in [*self.hidden, OTHER_ADDRESSES]:
            message = each.out_of(message)
        return message

    def find_app(self, name: str) -> App:
        """The App with this name or location. Raises ActionError if there is not exactly one."""
        if self._known is None:  # Only once for a run, because Windows takes most of a second.
            self._known = self.apps.apps()
        try:
            return find_app(name, self._known)
        except AppNameError as problem:
            raise ActionError(str(problem)) from problem

    def bring_to_front(self, mouse: GuardedMouse) -> None:
        """Does nothing without a Working window. Raises ActionError if it is not in front then."""
        if self.window:
            bring_to_front(self.window, self.apps, mouse)

    def require_in_front(self) -> None:
        """Raise ActionError if there is a Working window and it is not in front now."""
        if self.window and not is_in_front(self.window, self.apps):
            raise ActionError(f'The window "{self.window.title}" is not in front any more')


def is_in_front(window: AppWindow, apps: AppsBackend) -> bool:
    """Whether the window, or a dialog or menu of its own, is in front and can be used."""
    front = apps.front_window()
    return front is not None and front.id == window.id and not apps.is_minimised(window)


def bring_to_front(window: AppWindow, apps: AppsBackend, mouse: GuardedMouse) -> None:
    """Returns only once the window really is in front, and raises ActionError otherwise.

    What Windows answers is not enough, because it can say yes for a window that never comes.
    """
    if not apps.is_showing(window):
        raise ActionError(f'The window "{window.title}" is not there any more')
    if apps.has_more_rights(window):
        raise ActionError(
            f'The window "{window.title}" runs as administrator, so Windows does not let '
            "GhostCrawler use it"
        )
    if is_in_front(window, apps):
        return
    if apps.is_minimised(window):
        apps.restore(window)
        wait_until(lambda: not apps.is_minimised(window), RESTORE_TIMEOUT_S, mouse)
    apps.bring_to_front(window)
    if not wait_until(lambda: is_in_front(window, apps), FRONT_TIMEOUT_S, mouse):
        raise ActionError(f'Windows did not bring the window "{window.title}" to the front')


def wait_until(happened: Callable[[], bool], timeout_s: float, mouse: GuardedMouse) -> bool:
    """Whether it happened in time. A Stop ends the wait."""
    for _ in range(math.ceil(timeout_s / POLL_S)):
        if happened():
            return True
        mouse.wait(POLL_S)
    return happened()
