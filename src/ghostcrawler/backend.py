"""The boundary between GhostCrawler and the real mouse."""

import sys
from collections.abc import Sequence
from typing import Protocol

from ghostcrawler.geometry import Monitor, Point


class MouseBackend(Protocol):
    """A mouse and the monitors it can reach, all in physical pixels.

    Any method may raise OSError when the desktop refuses the request.
    """

    def monitors(self) -> Sequence[Monitor]: ...

    def position(self) -> Point: ...

    def move_to(self, target: Point) -> None:
        """Ask for the pointer to be put on target. It may arrive slightly later."""
        ...


class FakeMouseBackend:
    """An in-memory mouse that records the moves made with it."""

    def __init__(
        self,
        start: Point = Point(0, 0),
        monitors: Sequence[Monitor] = (Monitor(0, 0, 1920, 1080),),
    ) -> None:
        self.moves: list[Point] = []
        self._monitors = monitors
        self._position = start

    def monitors(self) -> Sequence[Monitor]:
        return self._monitors

    def position(self) -> Point:
        return self._position

    def move_to(self, target: Point) -> None:
        self.moves.append(target)
        self._position = target


def real_mouse() -> MouseBackend:
    """The mouse of the PC this is running on. Raises OSError anywhere but Windows."""
    if sys.platform != "win32":
        raise OSError("Controlling the real mouse only works on Windows")
    from ghostcrawler.windows import WindowsMouseBackend

    return WindowsMouseBackend()
