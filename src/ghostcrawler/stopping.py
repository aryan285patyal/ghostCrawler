"""Lets the user take the mouse back while GhostCrawler is using it."""

import math
import time
from collections import deque

from ghostcrawler.backend import MouseBackend
from ghostcrawler.geometry import Point

STOP_DISTANCE_PX = 40
"""How far the mouse must be moved by hand. A knocked desk moves it much less."""
FORGET_AFTER_S = 0.5
"""About how long movement by hand counts for while a Move keeps putting the pointer back."""
LATE_MOVES = 5
"""Windows may still be catching up with this many of the latest places."""


class MouseStopped(Exception):
    """The user took the mouse back. The message says how."""


class StopWatch:
    """Notices Esc, and the mouse being moved by hand from where this program put it.

    Moving it by hand means nothing until the program has first used the mouse.
    """

    def __init__(self, mouse: MouseBackend) -> None:
        self._mouse = mouse
        self._places: deque[Point] = deque(maxlen=LATE_MOVES)
        self._monitors = mouse.monitors()
        self._before_put: Point | None = None
        self._pushed = (0.0, 0.0)
        self._put_at = 0.0
        mouse.escape_pressed()  # Forget any press from before now.

    def check(self) -> None:
        """Raise MouseStopped if the user wants the mouse back."""
        if self._mouse.escape_pressed():
            raise MouseStopped("Esc was pressed")
        if self._places and math.hypot(*self._push()) >= STOP_DISTANCE_PX:
            raise MouseStopped("the mouse was moved by hand")

    def move_to(self, target: Point) -> None:
        """Put the pointer somewhere, unless the user wants the mouse back."""
        self.check()
        if self._places:
            self._pushed = self._push()
        self._before_put = self._position()
        self._mouse.move_to(target)
        if not any(target in monitor for monitor in self._monitors):
            target = self._mouse.position()  # Windows keeps it on the monitors.
        self._places.append(target)
        self._put_at = time.perf_counter()

    def use_from(self, start: Point) -> None:
        """The mouse is about to be used, so moving it away from start by hand now counts."""
        if not self._places:
            self._places.append(start)

    def _push(self) -> tuple[float, float]:
        """How far the pointer has been moved by hand, across and down.

        A Move puts the pointer back many times a second, so this adds up what was undone.
        """
        kept = math.exp((self._put_at - time.perf_counter()) / FORGET_AFTER_S)
        across, down = (part * kept for part in self._pushed)
        at = self._position()
        # If it has not left where it was, Windows ignored the Move. That is not a hand either.
        if at and at != self._before_put and at not in self._places:
            across += at.x - self._places[-1].x
            down += at.y - self._places[-1].y
        return across, down

    def _position(self) -> Point | None:
        try:
            return self._mouse.position()
        except OSError:  # Such as while Windows asks for permission. That is not a stop.
            return None
