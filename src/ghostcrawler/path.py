"""The shape of a Move: where the pointer should be at each moment. No Windows calls."""

import math
import random
from bisect import bisect_right
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import accumulate, pairwise

from ghostcrawler.figures import FIGURES, Outline
from ghostcrawler.geometry import Area, Point, surrounding
from ghostcrawler.settings import MouseSettings, Speed

PointerPath = Callable[[float], Point]
"""Gives the pixel to be on when a fraction (0 to 1) of the Move's time has passed."""

CURVE_STEPS = 100


class PathError(Exception):
    """No path does what was asked. The message is shown to the user."""


def plan_path(
    start: Point,
    target: Point,
    settings: MouseSettings,
    seed: int | None = None,
    monitors: Sequence[Area] = (),
    figure_at: float | None = None,
) -> PointerPath:
    """A line from start to target that bows to one side, with Jitter to either side of it.

    Part-way, at a fraction of the line that is random unless given, it can trace a Figure.
    The speed setting decides how quickly each part of the path is covered.
    The same seed gives the same path. Points are kept on the desktop, if there are monitors.
    Raises PathError if the Figure does not fit on them.
    """
    desktop = surrounding(monitors) if monitors else None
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
    figure_rng = random.Random(None if seed is None else f"figure {seed}")
    at = figure_rng.uniform(0.2, 0.8)  # Drawn even if not used, so that the choice stays.
    if figure_at is not None:
        at = figure_at
    name = settings.figure
    if name == "random":
        name = figure_rng.choice(list(FIGURES))
    # Jitter fades out at the ends of each part of the line. A Figure splits it into two.
    ends = [0.0, length] if name == "none" else [0.0, length * curve.at(at)[0], length]

    def on_line(progress: float) -> tuple[float, float]:
        along, aside = curve.at(progress)
        # To the side means at right angles to the straight line, where (across, down) turns
        # into (-down, across). Both are as long as the Move, as along and aside are fractions.
        if offsets:
            covered = length * along
            jitter = _interpolate(offsets, covered / spacing_px)
            begin, end = ends[-2:] if covered > ends[1] else ends[:2]
            aside += jitter * _fade(covered - begin, end - begin, spacing_px) / length
        return across * along - down * aside, down * along + across * aside

    def pixel(x: float, y: float) -> Point:
        point = Point(start.x + round(x), start.y + round(y))
        return desktop.nearest(point) if desktop else point

    if name == "none":
        return lambda time_passed: pixel(*on_line(_distance_covered(time_passed, settings.speed)))

    joint = pixel(*on_line(at))  # A pixel, because the line itself may run off the desktop.
    direction = (across / length, down / length) if length else (1.0, 0.0)
    figure = _fit_figure(name, settings.figure_size_px, joint, direction, monitors)
    line_px = length * curve.length
    before_px = at * line_px

    def path(time_passed: float) -> Point:
        covered = _distance_covered(time_passed, settings.speed) * (line_px + figure.length)
        if covered < before_px:
            return pixel(*on_line(covered / line_px))
        if covered <= before_px + figure.length:
            return figure.at(covered - before_px)
        return pixel(*on_line(min(1.0, (covered - figure.length) / line_px)))

    return path


@dataclass(frozen=True)
class _PlacedFigure:
    """A Figure at its place on the desktop."""

    outline: Outline

    @cached_property
    def _lengths(self) -> list[float]:
        """How far around the Figure it is to each of its points."""
        return list(accumulate((math.dist(a, b) for a, b in pairwise(self.outline)), initial=0.0))

    @property
    def length(self) -> float:
        return self._lengths[-1]

    def at(self, covered: float) -> Point:
        """The pixel this far around."""
        index = min(max(bisect_right(self._lengths, covered), 1), len(self.outline) - 1) - 1
        part = (covered - self._lengths[index]) / (self._lengths[index + 1] - self._lengths[index])
        (ax, ay), (bx, by) = self.outline[index], self.outline[index + 1]
        return Point(round(ax + part * (bx - ax)), round(ay + part * (by - ay)))


def _fit_figure(
    name: str,
    size_px: float,
    joint: Point,
    direction: tuple[float, float],
    monitors: Sequence[Area],
) -> _PlacedFigure:
    """Put a Figure on whichever side of the line has room for it, starting and ending at joint."""
    across, down = direction
    for side in (1, -1):
        figure = _PlacedFigure(
            [
                (
                    joint.x + size_px * (across * along - down * aside * side),
                    joint.y + size_px * (down * along + across * aside * side),
                )
                for along, aside in FIGURES[name]()
            ]
        )
        # Close enough together to notice any gap between monitors that is worth noticing.
        checks = [figure.at(figure.length * step / 400) for step in range(401)]
        if not monitors or all(any(point in area for area in monitors) for point in checks):
            return figure
    raise PathError(f"A {name} {size_px:g} px wide does not fit on either side of the Move here")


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

    @property
    def length(self) -> float:
        return self._lengths[-1] if self.bow else 1.0

    def at(self, progress: float) -> tuple[float, float]:
        """How far along the line, and to the side, after a fraction of the curve's length."""
        if not self.bow:
            return progress, 0.0
        wanted = progress * self._lengths[-1]
        index = min(bisect_right(self._lengths, wanted), CURVE_STEPS) - 1
        before, after = self._lengths[index], self._lengths[index + 1]
        return self._bezier((index + (wanted - before) / (after - before)) / CURVE_STEPS)

    def _bezier(self, t: float) -> tuple[float, float]:
        return 2 * self.lean * t * (1 - t) + t * t, 4 * self.bow * t * (1 - t)

    @cached_property
    def _lengths(self) -> list[float]:
        """How far along the curve it is to each of CURVE_STEPS + 1 equally spaced values of t."""
        points = [self._bezier(step / CURVE_STEPS) for step in range(CURVE_STEPS + 1)]
        return list(accumulate((math.dist(a, b) for a, b in pairwise(points)), initial=0.0))


def random_curve(curve_std: float, rng: random.Random) -> Curve:
    """A curve bowing by a normally distributed amount, widest 30% to 70% of the way along."""
    # The widest point is at t = 0.5, which is 0.25 + lean / 2 of the way along.
    return Curve(bow=rng.gauss(0, curve_std), lean=rng.uniform(0.1, 0.9))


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
    if not length:
        return 0.0
    reach = min(spacing_px, length / 2)
    t = max(0.0, min(1.0, covered / reach, (length - covered) / reach))
    return t * t * (3 - 2 * t)
