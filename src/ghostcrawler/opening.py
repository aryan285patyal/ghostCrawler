"""Opening an App in a new window, and waiting until that window can be used."""

import time
from collections.abc import Callable, Sequence
from threading import Thread

from ghostcrawler.action_error import ActionError
from ghostcrawler.actions import OpenAction
from ghostcrawler.apps import App, AppsBackend, AppWindow
from ghostcrawler.browser_profiles import find_profile
from ghostcrawler.open_with import Hidden, as_given, require_file
from ghostcrawler.sizing import give_size
from ghostcrawler.stopping import GuardedMouse
from ghostcrawler.working_window import WorkingWindow, bring_to_front

LOOK_EVERY_S = 0.05
CAME_TO_FRONT_S = 2
"""How long a window that was open already has to stay in front, without a new one coming, to be
the App's only one. On a real PC new ones came within 1.1 seconds."""
WAS_IN_FRONT_S = 5
"""The same if it was in front before. Longer, because then nothing shows that the App chose it."""
ONE_WINDOW = "No new window came, so the one that was already open is used"


def open_app(action: OpenAction, working: WorkingWindow, mouse: GuardedMouse) -> str | None:
    """Make the App's new window the Working window, in front, and return a note for the user.

    A Stop ends the wait, and leaves the App as it is.
    """
    app = working.find_app(action.app)
    limit_s = working.settings.open_timeout_s if action.timeout_s is None else action.timeout_s
    window, note = _wait_for_window(app, limit_s, working.apps, mouse, _starter(action, app, working))
    give_size(action.size, window, working.apps, mouse)
    working.window = window
    return note


def _starter(action: OpenAction, app: App, working: WorkingWindow) -> Callable[[], None]:
    """What asks for the App to be started, once what it is given has been checked again: a long
    list may have come before. The working window then keeps that out of messages."""
    apps, profile, value = working.apps, None, None
    if action.profile is not None:
        profile = find_profile(action.profile, app, apps)
    if action.with_ is not None:
        require_file(action.with_)
        value = as_given(action.with_)
        working.hidden.append(Hidden.in_value(value))
    if profile or value:
        return lambda: apps.open_app_with(app, profile, value)
    return lambda: apps.open_app(app)


def _wait_for_window(
    app: App, limit_s: float, apps: AppsBackend, mouse: GuardedMouse, start: Callable[[], None]
) -> tuple[AppWindow, str | None]:
    old = [window.id for window in apps.windows(app)]
    was_in_front = apps.front_window()
    asked = _Asked(app, start)
    began = time.perf_counter()
    waited_s = 0.0
    chosen: AppWindow | None = None
    chosen_since_s = 0.0
    while True:
        asked.check()
        # The waits count too, because a fake one takes no time.
        passed_s = max(waited_s, time.perf_counter() - began)
        windows = apps.windows(app)
        new = [window for window in windows if window.id not in old]
        if found := _first_usable(new, apps):
            if _is_brought_to_front(found, apps, mouse):
                return found, None
        front = apps.front_window()
        if new or asked.is_going_on or not front or front.id not in old:
            chosen = None
        else:
            if not chosen or chosen.id != front.id:
                chosen, chosen_since_s = front, passed_s
            stayed = was_in_front is not None and was_in_front.id == front.id
            # With a short limit, half of it has to be enough.
            enough_s = WAS_IN_FRONT_S if stayed else min(CAME_TO_FRONT_S, limit_s / 2)
            if passed_s - chosen_since_s >= enough_s and _first_usable([front], apps):
                if _is_brought_to_front(front, apps, mouse):
                    return front, ONE_WINDOW
        if passed_s >= limit_s:
            raise ActionError(_why_not(app, new, bool(old), limit_s))
        mouse.wait(LOOK_EVERY_S)
        waited_s += LOOK_EVERY_S


def _first_usable(windows: Sequence[AppWindow], apps: AppsBackend) -> AppWindow | None:
    # One with more rights may never answer, and is refused with that as the reason.
    usable = (each for each in windows if apps.has_more_rights(each) or apps.is_responding(each))
    return next(usable, None)


def _is_brought_to_front(window: AppWindow, apps: AppsBackend, mouse: GuardedMouse) -> bool:
    """False if it is not the one, or not ready after all, so that waiting goes on.

    It may have gone, as the picture that some Apps show while they start does. Or it is busy
    again, and Windows does not bring such a window to the front.
    """
    try:
        bring_to_front(window, apps, mouse)
    except ActionError:
        if apps.is_showing(window) and _first_usable([window], apps):
            raise
        return False
    return True


def _why_not(app: App, new: Sequence[AppWindow], had_one: bool, limit_s: float) -> str:
    limit = f"within {limit_s:g} seconds"
    if new:
        return f'The window "{new[0].title}" of {app.name} did not respond {limit}'
    if had_one:
        return (
            f"No new window of {app.name} came {limit}. "
            "To use one that is already open, use Switch"
        )
    return f"No window of {app.name} came {limit}"


class _Asked:
    """Windows has been asked to open an App.

    In a thread of its own, so that a Stop and the limit still work while Windows is busy with it
    or asks the user something. The thread does not keep the program from ending.
    """

    def __init__(self, app: App, start: Callable[[], None]) -> None:
        self._app = app
        self._start = start
        self._failure: Exception | None = None
        self._thread = Thread(target=self._ask, name="open", daemon=True)
        self._thread.start()

    @property
    def is_going_on(self) -> bool:
        return self._thread.is_alive()

    def check(self) -> None:
        """Give it a moment if it is still going on. Raises ActionError if Windows refused."""
        self._thread.join(LOOK_EVERY_S)
        if isinstance(self._failure, OSError):
            raise ActionError(
                f"Windows could not open {self._app.name}: {self._failure}"
            ) from self._failure
        if self._failure:
            raise self._failure

    def _ask(self) -> None:
        try:
            self._start()
        except Exception as failure:
            self._failure = failure
