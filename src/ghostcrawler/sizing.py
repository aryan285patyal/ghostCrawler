"""Giving a window the size that an Open or Switch asks for."""

from ghostcrawler.action_error import ActionError
from ghostcrawler.apps import AppsBackend, AppWindow
from ghostcrawler.geometry import Area
from ghostcrawler.stopping import GuardedMouse
from ghostcrawler.window_size import Size
from ghostcrawler.working_window import wait_until

SIZE_TIMEOUT_S = 0.7
"""How long a window gets to take its size each time it is asked."""
TRIES = 3
"""More than one, because a window can change size by itself once it is no longer maximised or
has reached another monitor."""


def give_size(size: Size | None, window: AppWindow, apps: AppsBackend, mouse: GuardedMouse) -> None:
    """Returns only once the window has the size, and raises ActionError otherwise.

    Without a size it stays as it is. The window must not be minimised. With a width and height it
    is also moved as far as it takes for the whole of it to be seen, because no point can be
    clicked in a part that is on no monitor.
    """
    if size is None:
        return

    def has_it() -> bool:
        if size == "maximised":
            return apps.is_maximised(window)
        area = apps.visible_area(window)
        return not apps.is_maximised(window) and (area.width, area.height) == (
            size.width,
            size.height,
        )

    def wanted_place() -> Area:
        assert size is not None and size != "maximised"
        now = apps.visible_area(window)
        place = Area(now.left, now.top, now.left + size.width, now.top + size.height)
        return place.moved_into(apps.room(window))

    if has_it() and (size == "maximised" or apps.visible_area(window) == wanted_place()):
        return
    for _ in range(TRIES):
        if size == "maximised":
            apps.maximise(window)
        else:
            if apps.is_maximised(window):
                apps.restore(window)
                if not wait_until(lambda: not apps.is_maximised(window), SIZE_TIMEOUT_S, mouse):
                    continue
            apps.place(window, wanted_place())
        if wait_until(has_it, SIZE_TIMEOUT_S, mouse):
            return
    area = apps.visible_area(window)
    wanted = size if size == "maximised" else f"{size.width} by {size.height} pixels"
    raise ActionError(
        f'The window "{window.title}" did not become {wanted}. It is {area.width} by '
        f"{area.height} pixels. Its App or the scaling of the screen may not allow the size "
        "asked for"
    )
