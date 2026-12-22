"""The shape of a Move: where the pointer should be at each moment. No Windows calls."""

import math
import random
from bisect import bisect_right
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import accumulate, pairwise

from ghostcrawler.geometry import Area, Point
from ghostcrawler.settings import MouseSettings, Speed

PointerPath = Callable[[float], Point]
"""Gives the pixel to be on when a fraction (0 to 1) of the Move's time has passed."""

CURVE_STEPS = 100


def plan_path(
    start: Point,
    target: Point,
    settings: MouseSettings,
    seed: int | None = None,
    desktop: Area | None = None,
) -> PointerPath:
    """A line from start to target that bows to one side, with Jitter to either side of it.

    The speed setting decides how quickly each part of the path is covered.
    The same seed gives the same path. Points are kept inside desktop, if there is one.
    """
    across, down = target.x - start.x, target.y - start.y
    length = math.hypot(across, down)
    spacing_px = settings.jitter_spacing_px
    offsets = (
        control_offsets(length, settings.jitter_std_px, spacing_px, random.Random(seed))
        if length and settings.jitter_std_px
        else []
    )
    # Its own random numbers, so that tuning the Jitter leaves the curve as it was.
    curve = random_curve(
        settings.curve_std, random.Random(None if seed is None else f"curve {seed}")
    )

    def path(time_passed: float) -> Point:
        along, bow = curve.at(_distance_covered(time_passed, settings.speed))
        # To the side means at right angles to the straight line, where (across, down) turns
        # into (-down, across). Both are as long as the Move, as along and aside are fractions.
        aside = bow
        if offsets:
            covered = length * along
            jitter = _interpolate(offsets, covered / spacing_px)
            aside += jitter * _fade(covered, length, spacing_px) / length
        x, y = across * along - down * aside, down * along + across * aside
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


@dataclass(frozen=True)
class Curve:
    """A smooth bow away from a straight line, in fractions of the line's length.

    It is a quadratic Bezier curve, which can only turn one way. Its middle control point is
    `lean` of the way along and twice `bow` to the side, so it is `bow` wide at its widest.
    """

    bow: float
    lean: float
    lengths: Sequence[float]
    """How far along the curve each of its equally spaced parameter values is."""

    def at(self, progress: float) -> tuple[float, float]:
        """How far along the line, and to the side, after a fraction of the curve's length."""
        if not self.bow:
            return progress, 0.0
        wanted = progress * self.lengths[-1]
        last = len(self.lengths) - 1
        index = min(bisect_right(self.lengths, wanted) - 1, last - 1)
        before, after = self.lengths[index], self.lengths[index + 1]
        return _bezier(self.bow, self.lean, (index + (wanted - before) / (after - before)) / last)


def random_curve(curve_std: float, rng: random.Random) -> Curve:
    """A curve bowing by a normally distributed amount, widest 30% to 70% of the way along."""
    bow = rng.gauss(0, curve_std)
    # The widest point is at parameter 0.5, which is 0.25 + lean / 2 of the way along.
    lean = rng.uniform(0.1, 0.9)
    points = [_bezier(bow, lean, step / CURVE_STEPS) for step in range(CURVE_STEPS + 1)]
    lengths = list(accumulate((math.dist(a, b) for a, b in pairwise(points)), initial=0.0))
    return Curve(bow, lean, lengths)


def _bezier(bow: float, lean: float, t: float) -> tuple[float, float]:
    return 2 * lean * t * (1 - t) + t * t, 4 * bow * t * (1 - t)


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


def _fade(covered: float, length: float, spacing_px: float) -> float:
    """0 at both ends of the line, rising smoothly to 1 within one spacing of them."""
    reach = min(spacing_px, length / 2)
    t = max(0.0, min(1.0, covered / reach, (length - covered) / reach))
    return t * t * (3 - 2 * t)
