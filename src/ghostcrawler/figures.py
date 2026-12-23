"""The closed shapes a Move can trace part-way.

Each is a function giving the shape's points in order, for a shape 1 wide at its widest. It
starts and ends at (0, 0), where the line is, and lies to the side of the line where the second
number is positive. The first number runs along the line. To add a shape, write its function
and list it in FIGURES.
"""

import math
from collections.abc import Callable
from itertools import pairwise

Outline = list[tuple[float, float]]


def circle() -> Outline:
    turns = [math.tau * step / 360 for step in range(361)]
    return [(math.sin(turn) / 2, (1 - math.cos(turn)) / 2) for turn in turns]


def triangle() -> Outline:
    """Three equal sides, with one corner on the line."""
    height = math.sqrt(3) / 2
    return [(0, 0), (0.5, height), (-0.5, height), (0, 0)]


def perimeter(outline: Outline) -> float:
    return sum(math.dist(a, b) for a, b in pairwise(outline))


FIGURES: dict[str, Callable[[], Outline]] = {"circle": circle, "triangle": triangle}
FIGURE_CHOICES = ("none", *FIGURES, "random")
