"""Finds what an Action names just before it goes there, and lets the user stop meanwhile."""

import threading
from collections.abc import Callable
from dataclasses import dataclass

from ghostcrawler.find import FindError, FindSettings, find
from ghostcrawler.geometry import Point
from ghostcrawler.model import ModelError, ModelSettings
from ghostcrawler.notes import hear_notes
from ghostcrawler.screen import Screen, ScreenError
from ghostcrawler.stopping import GuardedMouse

Finder = Callable[[str, int | None], Point]
"""Gives where a described thing is on the desktop, on the primary monitor unless given another."""

STOP_CHECKED_EVERY_S = 0.02


@dataclass(frozen=True)
class RecheckingFinder:
    """A Finder whose answer must still hold when the pointer reaches the target."""
    find: Finder

    def __call__(self, description: str, monitor: int | None) -> Point:
        return self.find(description, monitor)


def target_finder(model: ModelSettings = ModelSettings(), screen: Screen | None = None) -> Finder:
    """A Finder that uses `find`, on the real screen unless given another.

    It takes no other settings, because nobody sees the position before it is used, so the
    checks must not be turned off. It raises FindError if the thing is not found, and otherwise
    what `find` does.
    """
    settings = FindSettings(model=model)

    def look(description: str, monitor: int | None) -> Point:
        result = find([description], monitor=monitor, settings=settings, screen=screen)
        if result.not_found:
            raise FindError(str(result.not_found[0]))
        [sighting] = result.sightings
        assert sighting.desktop_position  # A screenshot's place is always known.
        return sighting.desktop_position

    return look


def look_for(
    description: str, monitor: int | None, finder: Finder, mouse: GuardedMouse
) -> tuple[Point, str | None]:
    """Where the described thing is, and anything the user should know about how it was found.

    Raises FindError if there is no answer to use, and MouseStopped at once if the user wants
    the mouse. A model can take a long time to answer, so it is asked in a thread of its own.
    After a Stop that thread is left to finish alone, and its answer is not used.
    """
    monitors = mouse.monitors()
    found: list[tuple[Point, str | None]] = []
    failed: list[Exception] = []
    notes: list[str] = []

    def work() -> None:
        try:
            with hear_notes(notes):
                place = finder(description, monitor)
            found.append((place, ". ".join(notes) or None))
        except Exception as failure:
            failed.append(failure)

    worker = threading.Thread(target=work, name="look", daemon=True)
    worker.start()
    while worker.is_alive():
        worker.join(STOP_CHECKED_EVERY_S)
        mouse.check()
    if failed:
        [failure] = failed
        if isinstance(failure, (FindError, ModelError, ScreenError, OSError)):
            raise FindError(". ".join([str(failure), *notes])) from failure
        reason = f"{type(failure).__name__}: {failure}"
        raise FindError(f"Could not look for {description}: {reason}") from failure
    # The position could be somewhere else by now, even if it is still on a monitor.
    if mouse.monitors() != monitors:
        raise FindError(f"The monitors changed while looking for {description}. Try again")
    return found[0]
