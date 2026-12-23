"""The boundary between GhostCrawler and the real mouse."""

import sys
import time
from collections.abc import Callable, Sequence
from typing import Protocol

from ghostcrawler.geometry import Area, Point
from ghostcrawler.settings import Button

StopCheck = Callable[[], None]
"""Raises an exception if whatever is going on should stop."""

CHECK_EVERY_S = 0.01


def pause(seconds: float, check: StopCheck) -> None:
    """Wait, checking often enough to stop within a small part of the time a person notices."""
    end = time.perf_counter() + seconds
    while (left := end - time.perf_counter()) > 0:
        time.sleep(min(left, CHECK_EVERY_S))
        check()


class MouseBackend(Protocol):
    """A mouse, the monitors it can reach in physical pixels, and the key that stops it.

    Any method may raise OSError when the desktop refuses the request.
    """

    def monitors(self) -> Sequence[Area]: ...

    def position(self) -> Point: ...

    def move_to(self, target: Point) -> None:
        """Ask for the pointer to be put on target. It may arrive slightly later."""
        ...

    def press(self, button: Button) -> None:
        """Push a button down. Windows keeps it down until it is released."""
        ...

    def release(self, button: Button) -> None: ...

    def wait(self, seconds: float, check: StopCheck) -> None:
        """Pause between inputs, calling check often. Whatever it raises ends the wait."""
        ...

    def escape_pressed(self) -> bool:
        """Whether the Esc key is down, or has been since this was last asked."""
        ...


class FakeMouseBackend:
    """An in-memory mouse that records what is done with it, and waits without taking time."""

    def __init__(
        self,
        start: Point = Point(0, 0),
        monitors: Sequence[Area] = (Area(0, 0, 1920, 1080),),
    ) -> None:
        self.calls: list[tuple[str, Point | Button | float]] = []
        """Each input in order, such as ("move", Point(1, 2)) or ("press", "left")."""
        self._monitors = monitors
        self._position = start

    def monitors(self) -> Sequence[Area]:
        return self._monitors

    def position(self) -> Point:
        return self._position

    def move_to(self, target: Point) -> None:
        self.calls.append(("move", target))
        self._position = target

    @property
    def moves(self) -> list[Point]:
        return [value for _, value in self.calls if isinstance(value, Point)]

    def press(self, button: Button) -> None:
        self.calls.append(("press", button))

    def release(self, button: Button) -> None:
        self.calls.append(("release", button))

    def wait(self, seconds: float, check: StopCheck) -> None:
        self.calls.append(("wait", seconds))
        check()

    def escape_pressed(self) -> bool:
        return False


def press(button: Button, mouse: MouseBackend | None = None) -> None:
    """Push a button down on the real mouse, unless given another.

    It stays down until `release`, or until this program ends. To keep one pressed for a time
    or during a Move, prefer `perform`, which always releases it. Raises OSError on failure.
    """
    (mouse or real_mouse()).press(button)


def release(button: Button, mouse: MouseBackend | None = None) -> None:
    """Let go of a button on the real mouse, unless given another. Raises OSError on failure."""
    (mouse or real_mouse()).release(button)


def real_mouse() -> MouseBackend:
    """The mouse of the PC this is running on. Raises OSError anywhere but Windows."""
    if sys.platform != "win32":
        raise OSError("Controlling the real mouse only works on Windows")
    from ghostcrawler.windows import WindowsMouseBackend

    return WindowsMouseBackend()
