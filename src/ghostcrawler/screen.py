"""Screenshots of a whole monitor, in physical pixels."""

import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from ghostcrawler.geometry import Area, Point, surrounding

if TYPE_CHECKING:
    # Not imported when running: loading Pillow would slow down every other command.
    from PIL import Image


class ScreenError(Exception):
    """A screenshot could not be taken as asked. The message is shown to the user."""


@dataclass(frozen=True)
class Screenshot:
    """An image of part of the desktop, one image pixel for each physical pixel."""

    image: "Image.Image"
    area: Area
    """Where the image was on the desktop when it was taken."""


@dataclass(frozen=True)
class ShownWindow:
    """A window that was showing on the desktop. Others may have covered part of it."""

    title: str
    area: Area


class Screen(Protocol):
    """The monitors and what they show. Any method may raise OSError."""

    def monitors(self) -> Sequence[Area]: ...

    def grab(self, area: Area) -> "Image.Image":
        """An image of exactly the pixels in area."""
        ...

    def windows(self) -> Sequence[ShownWindow]:
        """The windows that are showing, from the front to the back."""
        ...


class FakeScreen:
    """A desktop that always looks like the given image. Without monitors, it is all one."""

    def __init__(
        self,
        desktop: "Image.Image",
        monitors: Sequence[Area] = (),
        windows: Sequence[ShownWindow] = (),
    ) -> None:
        self._desktop = desktop
        self._windows = windows
        self._monitors = monitors or [Area(0, 0, desktop.width, desktop.height)]

    def monitors(self) -> Sequence[Area]:
        return self._monitors

    def grab(self, area: Area) -> "Image.Image":
        return crop(self._desktop, surrounding(self._monitors), area)

    def windows(self) -> Sequence[ShownWindow]:
        return self._windows


def capture(monitor: int = 1, screen: Screen | None = None) -> Screenshot:
    """Take a screenshot of one whole monitor, of the real screen unless given another.

    Monitor 1 is the primary one. The others follow from left to right.
    Raises ScreenError if there is no such monitor or it changes meanwhile, and OSError if Windows refuses.
    """
    screen = screen or real_screen()
    area = area_of(monitor, screen)
    image = screen.grab(area)
    if area not in screen.monitors():
        raise ScreenError(f"Monitor {monitor} changed during the screenshot. Try again")
    return Screenshot(image, area)


def area_of(monitor: int, screen: Screen) -> Area:
    """Where a monitor is on the desktop. Raises ScreenError if there is no such monitor."""
    monitors = dict(enumerate(_numbered(screen.monitors()), start=1))
    if monitor not in monitors:
        choices = (
            f"{number}: {area}{', primary' if number == 1 else ''}"
            for number, area in monitors.items()
        )
        raise ScreenError("\n".join([f"There is no monitor {monitor}. Choose from:", *choices]))
    return monitors[monitor]


def real_screen() -> Screen:
    """The screen of the PC this is running on. Raises OSError anywhere but Windows."""
    if sys.platform != "win32":
        raise OSError("Capturing the real screen only works on Windows")
    from ghostcrawler.windows import WindowsScreen

    return WindowsScreen()


def crop(desktop: "Image.Image", covers: Area, area: Area) -> "Image.Image":
    """The part of an image of the desktop that shows area. covers is what the image shows."""
    return desktop.crop(
        (
            area.left - covers.left,
            area.top - covers.top,
            area.right - covers.left,
            area.bottom - covers.top,
        )
    )


def _numbered(monitors: Sequence[Area]) -> list[Area]:
    # Windows lists them in no particular order, but always puts (0, 0) on the primary one.
    return sorted(monitors, key=lambda area: (Point(0, 0) not in area, area.left, area.top))
