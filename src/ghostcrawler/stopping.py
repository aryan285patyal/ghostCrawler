"""Lets the user take the mouse back while GhostCrawler is using it or the keyboard."""

import math
from collections.abc import Sequence

from ghostcrawler.backend import MouseBackend
from ghostcrawler.geometry import Area, Point
from ghostcrawler.settings import Button

STOP_DISTANCE_PX = 40
"""How far the mouse must be moved by hand. A knocked desk moves it much less."""


class MouseStopped(Exception):
    """The user took the mouse back. The message says how."""


class GuardedMouse:
    """A mouse that raises MouseStopped once the user wants it back.

    That is when they press Esc, or move it by hand from where this program put it. Moving it
    means nothing until the program has first used it.
    """

    def __init__(self, mouse: MouseBackend) -> None:
        self._mouse = mouse
        self._target: Point | None = None
        self._put: Point | None = None
        """Where the pointer really was just after it was last put somewhere."""
        self._pushed = (0, 0)
        mouse.escape_pressed()  # Forget any press from before now.

    def check(self) -> None:
        """Raise MouseStopped if the user wants the mouse back."""
        if self._mouse.escape_pressed():
            raise MouseStopped("Esc was pressed")
        if math.hypot(*self._push()) >= STOP_DISTANCE_PX:
            raise MouseStopped("the mouse was moved by hand")

    def start_action(self) -> None:
        """Forget small knocks from earlier Actions, which could add up over a long list."""
        self._pushed = (0, 0)
        if self._put:
            self._target = self._put = self.position_if_readable() or self._put

    def use_from(self, start: Point) -> None:
        """The mouse is about to be used, so moving it away from start by hand now counts."""
        if not self._put:
            self._target = self._put = start

    def move_to(self, target: Point) -> Point:
        """Put the pointer on target, and return where it really is straight afterwards."""
        self.check()
        self._pushed = self._push()
        self._mouse.move_to(target)
        self._target = target
        # Not always the target: Windows keeps the pointer on the monitors.
        self._put = self.position_if_readable() or target
        return self._put

    def wait(self, seconds: float) -> None:
        self._mouse.wait(seconds, self.check)

    def press(self, button: Button) -> None:
        self._mouse.press(button)

    def release(self, button: Button) -> None:
        self._mouse.release(button)

    def monitors(self) -> Sequence[Area]:
        return self._mouse.monitors()

    def position(self) -> Point:
        return self._mouse.position()

    def position_if_readable(self) -> Point | None:
        """None if Windows will not say, such as while it asks for permission."""
        try:
            return self._mouse.position()
        except OSError:
            return None

    def _push(self) -> tuple[int, int]:
        """How far the pointer has been moved by hand during this Action, across and down.

        A Move puts the pointer back many times a second, so this adds up what was undone.
        """
        across, down = self._pushed
        if not self._put:
            return across, down
        at = self.position_if_readable()
        # On the target is where it belongs, even if it got there a moment late.
        if at and at != self._target:
            across += at.x - self._put.x
            down += at.y - self._put.y
        return across, down
