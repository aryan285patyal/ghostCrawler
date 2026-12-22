"""The shape of a Move: where the pointer should be at each moment. No Windows calls."""

import math
import random
from collections.abc import Callable, Sequence

from ghostcrawler.geometry import Area, Point
from ghostcrawler.settings import MouseSettings, Speed

PointerPath = Callable[[float], Point]
"""Gives the pixel to be on when a fraction (0 to 1) of the Move's time has passed."""


def plan_path(
    start: Point,
    target: Point,
    settings: MouseSettings,
    seed: int | None = None,
    desktop: Area | None = None,
) -> PointerPath:
    """A straight line from start to target, with Jitter to either side of it.

    The speed setting decides how quickly each part of the line is covered.
    The same seed gives the same path. Points are kept inside desktop, if there is one.
    """
    across, down = target.x - start.x, target.y - start.y
    length = math.hypot(across, down)
    spacing_px = settings.jitter_spacing_px
    offsets = control_offsets(length, settings.jitter_std_px, spacing_px, random.Random(seed))

    def path(time_passed: float) -> Point:
        progress = _distance_covered(time_passed, settings.speed)
        x, y = across * progress, down * progress
        if length and settings.jitter_std_px:
            travelled = length * progress
            sideways = _interpolate(offsets, travelled / spacing_px)
            sideways *= _fade(travelled, length, spacing_px)
            x -= sideways * down / length
            y += sideways * across / length
        point = Point(start.x + round(x), start.y + round(y))
        return desktop.nearest(point) if desktop else point

    return path


def _distance_covered(time_passed: float, speed: Speed) -> float:
    """The fraction of the way along the path to be at after a fraction of the time."""
    if speed == "constant":
        return time_passed
    # The minimum-jerk model of aimed hand movement (Flash and Hogan, 1985).
    t = time_passed
    return t * t * t * (10 - 15 * t + 6 * t * t)


def control_offsets(
    length: float, std_px: float, spacing_px: float, rng: random.Random
) -> list[float]:
    """How far to stray sideways at each control point, spacing_px apart, before fading."""
    count = math.ceil(length / spacing_px) + 1
    return [rng.gauss(0, std_px) for _ in range(count)]


def _interpolate(values: Sequence[float], position: float) -> float:
    """A smooth curve through values (a Catmull-Rom spline), read at a fractional index."""
    index = math.floor(position)
    t = position - index
    last = len(values) - 1
    a, b, c, d = (values[min(max(i, 0), last)] for i in range(index - 1, index + 3))
    return b + t / 2 * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)))


def _fade(travelled: float, length: float, spacing_px: float) -> float:
    """0 at both ends of the line, rising smoothly to 1 within one spacing of them."""
    reach = min(spacing_px, length / 2)
    t = max(0.0, min(1.0, travelled / reach, (length - travelled) / reach))
    return t * t * (3 - 2 * t)
