"""Points and areas on the desktop, in physical pixels."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    x: int
    y: int

    def __str__(self) -> str:
        return f"{self.x} {self.y}"


@dataclass(frozen=True)
class Monitor:
    """The pixels one monitor shows. The right and bottom edges are exclusive."""

    left: int
    top: int
    right: int
    bottom: int

    def __contains__(self, point: Point) -> bool:
        return self.left <= point.x < self.right and self.top <= point.y < self.bottom

    def __str__(self) -> str:
        return f"({self.left}, {self.top}) to ({self.right - 1}, {self.bottom - 1})"


def to_absolute(point: Point, desktop: Monitor) -> tuple[int, int]:
    """Convert a pixel to SendInput's 0 to 65535 scale across the whole virtual desktop.

    Aims at the middle of the pixel. Its edge can round to the neighbouring one.
    """

    def scale(offset: int, size: int) -> int:
        return (2 * offset + 1) * 65536 // (2 * size)

    return (
        scale(point.x - desktop.left, desktop.right - desktop.left),
        scale(point.y - desktop.top, desktop.bottom - desktop.top),
    )
