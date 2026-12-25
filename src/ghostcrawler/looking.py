"""Finds what an Action names just before it goes there, and lets the user stop meanwhile."""

import threading
from collections.abc import Callable

from ghostcrawler.find import FindError, FindSettings, find
from ghostcrawler.geometry import Point
from ghostcrawler.model import ModelSettings
from ghostcrawler.screen import Screen
from ghostcrawler.stopping import GuardedMouse

Finder = Callable[[str, int | None], Point]
"""Gives where a described thing is on the desktop, on the primary monitor unless given another."""

STOP_CHECKED_EVERY_S = 0.02


def target_finder(model: ModelSettings = ModelSettings(), screen: Screen | None = None) -> Finder:
    """A Finder that uses `find`, on the real screen unless given another.

    It takes no other settings, because nobody sees the position before it is used, so the
    checks must not be turned off. It raises FindError if the thing is not found, and otherwise
    what `find` does.
    """
    settings = FindSettings(model=model)

    def look(description: str, monitor: int | None) -> Point:
        result = find([description], monitor=monitor, settings=settings, screen=screen)
        for missing in result.not_found:
            raise FindError(str(missing))
        [sighting] = result.sightings
        assert sighting.desktop_position  # A screenshot's place is always known.
        return sighting.desktop_position

    return look


def look_for(description: str, monitor: int | None, finder: Finder, mouse: GuardedMouse) -> Point:
    """Where the described thing is. Raises MouseStopped at once if the user wants the mouse.

    A model can take a long time to answer, so it is asked in a thread of its own. After a Stop
    that thread is left to finish alone, and its answer is not used.
    """
    found: list[Point] = []
    failed: list[BaseException] = []

    def work() -> None:
        try:
            found.append(finder(description, monitor))
        except BaseException as failure:
            failed.append(failure)

    worker = threading.Thread(target=work, name="look", daemon=True)
    worker.start()
    while worker.is_alive():
        worker.join(STOP_CHECKED_EVERY_S)
        mouse.check()
    if failed:
        raise failed[0]
    return found[0]
