"""The checks the Bench runs. A new kind of Action needs one more entry in CHECKS."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ghostcrawler.actions import (
    Action,
    ActionResult,
    ClickAction,
    HoldAction,
    MoveAction,
    PressAction,
    TypeAction,
)
from ghostcrawler.bench.judging import Finding, Seen
from ghostcrawler.geometry import Point
from ghostcrawler.settings import CHARACTERS_PER_WORD

OFF_EVERY_MONITOR = Point(999_999, 999_999)
FIGURE_PX = 200
TYPED = "Héllo, wörld 🙂\nSecond line"
TYPING_S = 2
TYPING_SPEED = 60 * (len(TYPED) - 1) / CHARACTERS_PER_WORD / TYPING_S


@dataclass(frozen=True)
class Check:
    name: str
    asks: str
    """What is asked for, in the user's words."""
    section: str
    """The named part of the page to aim at."""
    action: Callable[[Point], Action]
    judge: Callable[[Seen, ActionResult], list[Finding]]


def _move(**options: Any) -> Callable[[Point], Action]:
    return lambda target: MoveAction(x=target.x, y=target.y, **options)


def _click(**options: Any) -> Callable[[Point], Action]:
    return lambda target: ClickAction(x=target.x, y=target.y, **options)


def _trace(figure: str) -> Callable[[Point], Action]:
    return _move(
        duration_s=3,
        curve_std=0,
        jitter_std_px=0,
        figure=figure,
        figure_size_px=FIGURE_PX,
        figure_at=0.5,
    )


def _traced(figure: str) -> Callable[[Seen, ActionResult], list[Finding]]:
    return lambda seen, result: [
        _reported(result),
        seen.landed(),
        seen.took(3),
        seen.traced(figure, FIGURE_PX),
        seen.pressed_nothing(),
    ]


def _reported(result: ActionResult) -> Finding:
    return Finding(result.ok, result.error or "GhostCrawler reports success")


def _refused(seen: Seen, result: ActionResult) -> list[Finding]:
    refusal = Finding("not on any monitor" in (result.error or ""), result.error or "was not refused")
    return [refusal, seen.stayed_still(), seen.pressed_nothing()]


def _keys(name: str, asks: str, keys: str, browser_keys: tuple[str, ...], times: int = 1) -> Check:
    return Check(
        name,
        asks,
        "Text",
        lambda _: PressAction(keys=keys, times=times),
        lambda seen, result: [
            _reported(result),
            seen.pressed_keys(browser_keys, times),
            seen.stayed_still(),
            seen.pressed_nothing(),
        ],
    )


CHECKS = [
    Check(
        "Go straight there",
        "A Move that takes no time",
        "Move A",
        _move(duration_s=0),
        lambda seen, result: [
            _reported(result),
            seen.landed(),
            seen.moved_at_once(),
            seen.pressed_nothing(),
        ],
    ),
    Check(
        "Move like a hand",
        "1 second, curved, slow at both ends",
        "Move B",
        _move(duration_s=1, seed=1),  # This seed's Curve is wide enough to notice.
        lambda seen, result: [
            _reported(result),
            seen.landed(),
            seen.took(1),
            seen.curved(),
            seen.sped_up_from_rest(1),
            seen.pressed_nothing(),
        ],
    ),
    Check(
        "Move in a straight line",
        "1 second, no Curve or Jitter, constant speed",
        "Move A",
        _move(duration_s=1, curve_std=0, jitter_std_px=0, speed="constant"),
        lambda seen, result: [
            _reported(result),
            seen.landed(),
            seen.took(1),
            seen.went_straight(),
            seen.kept_constant_speed(1),
            seen.pressed_nothing(),
        ],
    ),
    Check(
        "Trace a circle",
        "3 seconds, with a circle half-way",
        "Move B",
        _trace("circle"),
        _traced("circle"),
    ),
    Check(
        "Trace a triangle",
        "3 seconds, with a triangle half-way",
        "Move A",
        _trace("triangle"),
        _traced("triangle"),
    ),
    Check(
        "Left click",
        "Move there, then click",
        "Left",
        _click(click_hold_s=0.08),
        lambda seen, result: [
            _reported(result),
            seen.landed(),
            *seen.clicked("left", "Left", 0.08),
        ],
    ),
    Check(
        "Click without moving",
        "Click where the pointer already is",
        "Left",
        lambda _: ClickAction(click_hold_s=0.08),
        lambda seen, result: [_reported(result), *seen.clicked("left", "Left", 0.08)],
    ),
    Check(
        "Right click",
        "Move there, then right-click",
        "Right",
        _click(button="right", click_hold_s=0.08),
        lambda seen, result: [
            _reported(result),
            seen.landed(),
            *seen.clicked("right", "Right", 0.08),
        ],
    ),
    Check(
        "Long click",
        "Button down for half a second",
        "Long click",
        _click(click_hold_s=0.5),
        lambda seen, result: [
            _reported(result),
            seen.landed(),
            *seen.clicked("left", "Long click", 0.5),
        ],
    ),
    Check(
        "Hold the right button",
        "Kept down for 1 second without moving",
        "Long click",
        lambda _: HoldAction(button="right", hold_s=1),
        lambda seen, result: [_reported(result), *seen.clicked("right", "Long click", 1)],
    ),
    Check(
        "Hold during a Move",
        "Left button down for a whole Move",
        "Move B",
        _move(hold="left"),
        lambda seen, result: [_reported(result), seen.landed(), *seen.held_for_the_move("left")],
    ),
    Check(
        "Click something tiny",
        "A button 10 page pixels wide",
        "Tiny",
        _click(click_hold_s=0.08),
        lambda seen, result: [
            _reported(result),
            seen.landed(),
            *seen.clicked("left", "Tiny", 0.08),
        ],
    ),
    Check(
        "Click a text box",
        "Move there, then click",
        "Text",
        _click(click_hold_s=0.08),
        lambda seen, result: [
            _reported(result),
            seen.landed(),
            *seen.clicked("left", "Text", 0.08),
        ],
    ),
    Check(
        "Type text",
        "Two lines with accents and an emoji, in 2 seconds",
        "Text",
        lambda _: TypeAction(
            text=TYPED, words_per_minute=TYPING_SPEED, gap_variation=0.5, seed=12, typos=0
        ),
        lambda seen, result: [
            _reported(result),
            *seen.typed(TYPED, TYPING_S),
            seen.uneven_typing(),
            seen.stayed_still(),
            seen.pressed_nothing(),
        ],
    ),
    Check(
        "Correct a typo",
        "Mistype one letter, erase it with Backspace and correct it",
        "Text",
        lambda _: TypeAction(text="a", typos=100, seed=7),
        lambda seen, result: [
            _reported(result), seen.corrected_typo("a"), seen.stayed_still(), seen.pressed_nothing()
        ],
    ),
    _keys("Press a key", "Press Home once", "home", ("home",)),
    _keys("Press a shortcut", "Press Shift+End", "shift+end", ("shift", "end")),
    _keys("Repeat a key", "Press the left arrow three times", "left", ("arrowleft",), times=3),
    Check(
        "Reach the left edge",
        "The very first column of pixels",
        "Edge",
        _move(),
        lambda seen, result: [_reported(result), seen.landed(), seen.pressed_nothing()],
    ),
    Check(
        "Refuse an impossible click",
        "A point that is on no monitor",
        "Edge",
        lambda _: ClickAction(x=OFF_EVERY_MONITOR.x, y=OFF_EVERY_MONITOR.y),
        _refused,
    ),
]
