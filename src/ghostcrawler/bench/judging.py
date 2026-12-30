"""Decides from what the page saw whether an Action did what was asked."""

import math
from dataclasses import dataclass
from itertools import pairwise
from statistics import mean, pstdev
from typing import Literal, NamedTuple

from pydantic import BaseModel

from ghostcrawler.figures import FIGURES
from ghostcrawler.geometry import Point
from ghostcrawler.settings import Button

PRESS_TOLERANCE_S = 0.05
LEAST_CURVE = 0.03
"""How far a curved Move must stray, as a fraction of its length. Jitter strays far less."""


class PageEvent(BaseModel):
    """One thing the page saw the mouse or keyboard do, in page pixels and milliseconds.

    `Seen` holds copies whose positions have been converted to physical pixels.
    """

    kind: Literal["move", "down", "up", "text", "keydown", "keyup"]
    x: float
    y: float
    t: float
    button: str | None = None
    section: str | None = None
    """The named part of the page it happened in."""
    text: str | None = None
    """Everything in the text box, after each change to it."""
    key: str | None = None
    """The key name from the browser for a keydown or keyup."""


class Finding(NamedTuple):
    ok: bool
    detail: str


@dataclass(frozen=True)
class Seen:
    """What the page saw during one check, with positions in physical pixels."""

    events: list[PageEvent]
    start: Point
    target: Point
    tolerance: float

    @property
    def trail(self) -> list[PageEvent]:
        return [event for event in self.events if event.kind == "move"]

    def landed(self) -> Finding:
        if not self.trail:
            return Finding(False, "the page saw no movement")
        off = self._distance(self.trail[-1], self.target)
        return Finding(off <= self.tolerance, f"landed {off:.1f} px from the target")

    def stayed_still(self) -> Finding:
        return Finding(not self.trail, "the pointer moved" if self.trail else "did not move")

    def moved_at_once(self) -> Finding:
        if not self.trail:
            return Finding(False, "the page saw no movement")
        seen = (self.trail[-1].t - self.trail[0].t) / 1000
        return Finding(seen <= 0.1, f"moved for {seen:.2f} s")

    def took(self, asked_s: float) -> Finding:
        if len(self.trail) < 2:
            return Finding(False, "too little movement to time")
        # The first and last pixels of a natural Move are slow, so the page sees a bit less.
        seen = (self.trail[-1].t - self.trail[0].t) / 1000
        ok = 0.8 * asked_s <= seen <= asked_s + 0.1
        return Finding(ok, f"moved for {seen:.2f} s of {asked_s:g} s")

    def went_straight(self) -> Finding:
        return self._strayed(0, self.tolerance)

    def curved(self) -> Finding:
        length = math.dist((self.start.x, self.start.y), (self.target.x, self.target.y))
        return self._strayed(LEAST_CURVE * length, math.inf)

    def _strayed(self, least: float, most: float) -> Finding:
        if not self.trail:
            return Finding(False, "the page saw no movement")
        widest = max(abs(self._along_and_aside(event)[1]) for event in self.trail)
        detail = f"strayed up to {widest:.0f} px from the straight line"
        return Finding(least <= widest <= most, detail)

    def traced(self, figure: str, size_px: float) -> Finding:
        """Whether it went straight except for a whole Figure, half-way along on either side."""
        if not self.trail:
            return Finding(False, "the page saw no movement")
        length = math.dist((self.start.x, self.start.y), (self.target.x, self.target.y))
        trail = []
        for event in self.trail:
            along, aside = self._along_and_aside(event)
            trail.append((along * length, aside))

        def compare(side: int) -> tuple[float, float]:
            outline = [
                (length / 2 + along * size_px, aside * size_px * side)
                for along, aside in FIGURES[figure]()
            ]
            lines = [((0.0, 0.0), (length, 0.0)), *pairwise(outline)]
            strayed = max(min(_distance_to_side(seen, *line) for line in lines) for seen in trail)
            missed = max(min(math.dist(point, seen) for seen in trail) for point in outline)
            return strayed, missed

        strayed, missed = min(compare(1), compare(-1))
        # The page sees the pointer only so often, so there are gaps between what it saw.
        ok = strayed <= self.tolerance and missed <= size_px / 4
        return Finding(ok, f"strayed up to {strayed:.0f} px from a {figure} {size_px:g} px wide")

    def kept_constant_speed(self, asked_s: float) -> Finding:
        return self._covered_early(asked_s, 0.14, 0.26)

    def sped_up_from_rest(self, asked_s: float) -> Finding:
        return self._covered_early(asked_s, 0.0, 0.12)

    def _covered_early(self, asked_s: float, least: float, most: float) -> Finding:
        """How far it got in the first fifth of the time: 6% if natural, 20% if constant."""
        if len(self.trail) < 2:
            return Finding(False, "too little movement to judge the speed")
        # Counted back from the end, because the first pixels may be too slow to be seen.
        fifth = self.trail[-1].t - 0.8 * asked_s * 1000
        early = [event for event in self.trail if event.t <= fifth]
        covered = self._along_and_aside(early[-1])[0] if early else 0.0
        detail = f"covered {covered:.0%} of the way in the first fifth of the time"
        return Finding(least <= covered <= most, detail)

    def clicked(self, button: Button, section: str, asked_s: float) -> list[Finding]:
        presses = self._one_press()
        if isinstance(presses, Finding):
            return [presses]
        down, up = presses
        pressed = (up.t - down.t) / 1000
        off = self._distance(down, self.target)
        return [
            Finding(down.button == up.button == button, f"{down.button} button"),
            Finding(down.section == section, f"pressed in section: {down.section or 'none'}"),
            Finding(off <= self.tolerance, f"pressed {off:.1f} px from the target"),
            Finding(
                abs(pressed - asked_s) <= PRESS_TOLERANCE_S,
                f"pressed for {pressed:.2f} s of {asked_s:g} s",
            ),
        ]

    def held_for_the_move(self, button: Button) -> list[Finding]:
        """Whether a button was kept pressed for the whole Move, and only then."""
        presses = self._one_press()
        if isinstance(presses, Finding):
            return [presses]
        down, up = presses
        early, late = self._distance(down, self.start), self._distance(up, self.target)
        return [
            Finding(down.button == up.button == button, f"{down.button} button"),
            Finding(early <= self.tolerance, f"pressed {early:.1f} px from the start"),
            Finding(late <= self.tolerance, f"released {late:.1f} px from the target"),
        ]

    def _one_press(self) -> tuple[PageEvent, PageEvent] | Finding:
        presses = self._presses()
        if [event.kind for event in presses] != ["down", "up"]:
            kinds = ", ".join(event.kind for event in presses) or "nothing"
            return Finding(False, f"expected one press and release, saw {kinds}")
        return presses[0], presses[1]

    def _presses(self) -> list[PageEvent]:
        return [event for event in self.events if event.kind in ("down", "up")]

    def typed(self, text: str, asked_s: float) -> list[Finding]:
        """Whether a text typed into an empty box arrived whole, one character at a time."""
        changes = [event for event in self.events if event.kind == "text"]
        if not changes:
            return [Finding(False, "the page saw no typing")]
        seen = (changes[-1].t - changes[0].t) / 1000
        got = changes[-1].text or ""
        each = [event.text for event in changes] == [text[:n] for n in range(1, len(text) + 1)]
        return [
            Finding(got == text, f"the box has {len(got)} characters"),
            Finding(each, "one character at a time" if each else "not one character at a time"),
            Finding(abs(seen - asked_s) <= 0.1, f"typed for {seen:.2f} s of {asked_s:g} s"),
        ]

    def uneven_typing(self) -> Finding:
        times = [event.t for event in self.events if event.kind == "text"]
        gaps = [end - start for start, end in pairwise(times)]
        if len(gaps) < 2 or mean(gaps) <= 0:
            return Finding(False, "too little typing to measure its rhythm")
        variation = pstdev(gaps) / mean(gaps)
        return Finding(variation >= 0.2, f"gap variation was {variation:.0%} of the mean")

    def corrected_typo(self, letter: str) -> Finding:
        """Check the three changes to the box, preserving what was there before the test."""
        changes = [event for event in self.events if event.kind == "text"]
        if len(changes) == 3 and changes[0].text:
            wrong, erased, corrected = changes
            first = wrong.text or ""
            prefix = first[:-1]
            backspace = any(
                event.kind == "keydown" and event.key == "backspace"
                for event in self.events[self.events.index(wrong) + 1:self.events.index(erased)]
            )
            if (
                first[-1].isalpha() and first[-1] != letter and backspace
                and erased.text == prefix and corrected.text == prefix + letter
            ):
                return Finding(True, "a wrong letter was erased and corrected")
        return Finding(False, "did not see a wrong letter, Backspace and the correction")

    def pressed_nothing(self) -> Finding:
        kinds = ", ".join(event.kind for event in self._presses())
        return Finding(not kinds, f"unexpected: {kinds}" if kinds else "no buttons pressed")

    def pressed_keys(self, keys: tuple[str, ...], times: int) -> Finding:
        downs = [("keydown", key) for key in keys]
        ups = [("keyup", key) for key in reversed(keys)]
        got = [
            (event.kind, event.key) for event in self.events if event.kind in ("keydown", "keyup")
        ]
        if got == (downs + ups) * times:
            return Finding(True, f"pressed and released {'+'.join(keys)} {times} time(s)")
        shown = ", ".join(f"{kind} {key}" for kind, key in got) or "nothing"
        return Finding(False, f"saw {shown}")

    @staticmethod
    def _distance(event: PageEvent, point: Point) -> float:
        return max(abs(event.x - point.x), abs(event.y - point.y))

    def _along_and_aside(self, event: PageEvent) -> tuple[float, float]:
        """The fraction of the straight line covered, and pixels to the side of it."""
        dx, dy = self.target.x - self.start.x, self.target.y - self.start.y
        length = math.hypot(dx, dy) or 1.0
        x, y = event.x - self.start.x, event.y - self.start.y
        return (x * dx + y * dy) / length**2, (y * dx - x * dy) / length


def _distance_to_side(
    point: tuple[float, float], start: tuple[float, float], end: tuple[float, float]
) -> float:
    """How far a point is from the nearest part of the straight side from start to end."""
    across, down = end[0] - start[0], end[1] - start[1]
    covered = (point[0] - start[0]) * across + (point[1] - start[1]) * down
    part = max(0.0, min(1.0, covered / ((across**2 + down**2) or 1.0)))
    return math.dist(point, (start[0] + part * across, start[1] + part * down))
