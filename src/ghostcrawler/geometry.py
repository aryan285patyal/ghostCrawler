"""Points and areas on the desktop, in physical pixels."""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    x: int
    y: int

    def __str__(self) -> str:
        return f"({self.x}, {self.y})"


@dataclass(frozen=True)
class Area:
    """A rectangle of pixels, such as a monitor. The right and bottom edges are exclusive."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def __contains__(self, point: Point) -> bool:
        return self.left <= point.x < self.right and self.top <= point.y < self.bottom

    def nearest(self, point: Point) -> Point:
        """The pixel of this area closest to point."""
        return Point(
            min(max(point.x, self.left), self.right - 1),
            min(max(point.y, self.top), self.bottom - 1),
        )

    def moved_into(self, room: "Area") -> "Area":
        """This area, moved no further than it takes to be inside room. One that is too large for
        that starts at room's top-left."""
        left = max(room.left, min(self.left, room.right - self.width))
        top = max(room.top, min(self.top, room.bottom - self.height))
        return Area(left, top, left + self.width, top + self.height)

    def __str__(self) -> str:
        return f"{Point(self.left, self.top)} to {Point(self.right - 1, self.bottom - 1)}"


def surrounding(areas: Sequence[Area]) -> Area:
    """The smallest area that holds all of areas, such as the desktop around its monitors."""
    return Area(
        min(area.left for area in areas),
        min(area.top for area in areas),
        max(area.right for area in areas),
        max(area.bottom for area in areas),
    )


def to_absolute(point: Point, desktop: Area) -> tuple[int, int]:
    """Convert a pixel to SendInput's 0 to 65535 scale across the whole virtual desktop.

    Aims at the middle of the pixel. Its edge can round to the neighbouring one.
    """

    def scale(offset: int, size: int) -> int:
        return (2 * offset + 1) * 65536 // (2 * size)

    return (
        scale(point.x - desktop.left, desktop.width),
        scale(point.y - desktop.top, desktop.height),
    )
