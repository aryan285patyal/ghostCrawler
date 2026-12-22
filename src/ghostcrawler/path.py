"""The shape of a Move: where the pointer should be at each moment. No Windows calls."""

from ghostcrawler.geometry import Point


def straight_line(start: Point, target: Point, progress: float) -> Point:
    """The pixel that is `progress` (0 to 1) of the way from start to target."""
    return Point(
        start.x + round((target.x - start.x) * progress),
        start.y + round((target.y - start.y) * progress),
    )
