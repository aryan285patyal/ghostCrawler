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
PLACES_TO_TRY = 50
"""How many random places along a line to look for room for a Figure."""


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

    def pixel(along: float, aside: float) -> Point:
        # To the side means at right angles to the straight line, where (across, down) turns
        # into (-down, across). Both are as long as the Move, as along and aside are fractions.
        x, y = across * along - down * aside, down * along + across * aside
        point = Point(start.x + round(x), start.y + round(y))
        return desktop.nearest(point) if desktop else point

    ends = [0.0, length]  # Of the parts of the line. Jitter fades out at each.

    def on_line(progress: float) -> Point:
        along, aside = curve.at(progress)
        if offsets:
            covered = length * along
            jitter = _interpolate(offsets, covered / spacing_px)
            begin, end = ends[-2:] if covered > ends[1] else ends[:2]
            aside += jitter * _fade(covered - begin, end - begin, spacing_px) / length
        return pixel(along, aside)

    if name == "none":
        return lambda time_passed: on_line(_distance_covered(time_passed, settings.speed))

    direction = (across / length, down / length) if length else (1.0, 0.0)
    figure = None
    for _ in range(PLACES_TO_TRY if figure_at is None else 1):
        # A pixel, because the line itself may run off the desktop.
        joint = pixel(*curve.at(at))
        figure = _fit_figure(name, settings.figure_size_px, joint, direction, monitors)
        if figure:
            break
        at = figure_rng.uniform(0.2, 0.8)
    if figure is None:
        raise PathError(
            f"A {name} {settings.figure_size_px:g} px wide does not fit "
            "on either side of the Move here"
        )
    ends.insert(1, length * curve.at(at)[0])
    line_px = length * curve.relative_length
    before_px = at * line_px

    def path(time_passed: float) -> Point:
        covered = _distance_covered(time_passed, settings.speed) * (line_px + figure.length_px)
        if covered < before_px:
            return on_line(covered / line_px)
        if covered <= before_px + figure.length_px:
            return figure.at(covered - before_px)
        return on_line(min(1.0, (covered - figure.length_px) / line_px))

    return path


@dataclass(frozen=True)
class _PlacedFigure:
    """A Figure at its place on the desktop."""

    outline: Outline

    @cached_property
    def _lengths(self) -> list[float]:
        """How far around the Figure it is to each of its points."""
        return _lengths_to(self.outline)

    @property
    def length_px(self) -> float:
        return self._lengths[-1]

    def at(self, covered: float) -> Point:
        """The pixel this far around."""
        index, part = _locate(max(0.0, covered), self._lengths)
        (ax, ay), (bx, by) = self.outline[index], self.outline[index + 1]
        return Point(round(ax + part * (bx - ax)), round(ay + part * (by - ay)))


def _fit_figure(
    name: str,
    size_px: float,
    joint: Point,
    direction: tuple[float, float],
    monitors: Sequence[Area],
) -> _PlacedFigure | None:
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
        checks = [figure.at(figure.length_px * step / 400) for step in range(401)]
        if not monitors or all(any(point in area for area in monitors) for point in checks):
            return figure
    return None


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
    def relative_length(self) -> float:
        """The curve's length as a fraction of the straight line's."""
        return self._lengths[-1] if self.bow else 1.0

    def at(self, progress: float) -> tuple[float, float]:
        """How far along the line, and to the side, after a fraction of the curve's length."""
        if not self.bow:
            return progress, 0.0
        wanted = progress * self._lengths[-1]
        index, part = _locate(wanted, self._lengths)
        return self._bezier((index + part) / CURVE_STEPS)

    def _bezier(self, t: float) -> tuple[float, float]:
        return 2 * self.lean * t * (1 - t) + t * t, 4 * self.bow * t * (1 - t)

    @cached_property
    def _lengths(self) -> list[float]:
        """How far along the curve it is to each of CURVE_STEPS + 1 equally spaced values of t."""
        return _lengths_to([self._bezier(step / CURVE_STEPS) for step in range(CURVE_STEPS + 1)])


def _lengths_to(points: Outline) -> list[float]:
    """How far it is to each point, going through the ones before it."""
    return list(accumulate((math.dist(a, b) for a, b in pairwise(points)), initial=0.0))


def _locate(wanted: float, lengths: list[float]) -> tuple[int, float]:
    """The last point at or before a distance, and the fraction of the way on to the next one."""
    index = min(bisect_right(lengths, wanted), len(lengths) - 1) - 1
    return index, (wanted - lengths[index]) / (lengths[index + 1] - lengths[index])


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
    """0 at both ends of a part of the line, rising smoothly to 1 within one spacing of them."""
    if not length:
        return 0.0
    reach = min(spacing_px, length / 2)
    t = max(0.0, min(1.0, covered / reach, (length - covered) / reach))
    return t * t * (3 - 2 * t)
