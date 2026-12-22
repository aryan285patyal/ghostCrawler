"""The one path every Action takes to the real desktop."""

import math
import time

from ghostcrawler.actions import Action, ActionResult, ClickAction
from ghostcrawler.backend import MouseBackend, real_mouse
from ghostcrawler.geometry import Point, surrounding
from ghostcrawler.path import PointerPath, plan_path
from ghostcrawler.settings import Button, MouseSettings

# Windows applies injected input asynchronously, so the pointer can arrive a little late.
ARRIVAL_TIMEOUT_S = 0.1
ARRIVAL_POLL_S = 0.001


class ActionError(Exception):
    """An Action could not be carried out. The message is shown to the user."""


def perform(
    action: Action,
    mouse: MouseBackend | None = None,
    settings: MouseSettings = MouseSettings(),
) -> ActionResult:
    """Carry out an Action, on the real mouse unless given another.

    Anything the Action leaves out comes from the settings.
    Failures come back in the result rather than being raised.
    """
    began = time.perf_counter()
    start = end = None
    error = None
    try:
        mouse = mouse or real_mouse()
        settings = action.settings_with(settings)
        start = end = mouse.position()
        if action.x is not None and action.y is not None:
            end = _move(Point(action.x, action.y), start, action.seed, mouse, settings)
        if isinstance(action, ClickAction):
            _click(action.button, settings.click_hold_s, mouse)
    except (ActionError, OSError) as failure:
        error = str(failure)
        end = _position_if_readable(mouse)
    return ActionResult(
        ok=error is None,
        start=start,
        end=end,
        duration_s=time.perf_counter() - began,
        error=error,
    )


def _position_if_readable(mouse: MouseBackend | None) -> Point | None:
    try:
        return mouse.position() if mouse else None
    except OSError:
        return None


def _move(
    target: Point, start: Point, seed: int | None, mouse: MouseBackend, settings: MouseSettings
) -> Point:
    """Carry out a Move and return where the pointer was confirmed to be."""
    monitors = mouse.monitors()
    if not any(target in monitor for monitor in monitors):
        shown = "; ".join(str(monitor) for monitor in monitors)
        raise ActionError(f"{target} is not on any monitor. Monitors cover: {shown}")
    path = plan_path(start, target, settings, seed, surrounding(monitors))
    _follow(path, settings.duration_s, settings.sample_rate_hz, mouse)
    mouse.move_to(target)
    return _confirm_arrival(target, mouse)


def _click(button: Button, hold_s: float, mouse: MouseBackend) -> None:
    # Windows would keep the button down even after the program ends, so always release it.
    # Pressing is inside the try because Ctrl+C can arrive just after the press.
    try:
        mouse.press(button)
        mouse.wait(hold_s)
    finally:
        try:
            mouse.release(button)
        except OSError as failure:
            raise ActionError(f"The {button} button may still be pressed: {failure}") from failure


def _follow(
    path: PointerPath, duration_s: float, sample_rate_hz: float, mouse: MouseBackend
) -> None:
    """Update the pointer until duration_s is up, stopping just short of the target.

    Each point comes from the time that has really passed, so a late update catches up.
    """
    began = time.perf_counter()
    elapsed = 0.0
    while elapsed < duration_s:
        next_update = (math.floor(elapsed * sample_rate_hz) + 1) / sample_rate_hz
        time.sleep(max(0.0, min(next_update, duration_s) - elapsed))
        elapsed = time.perf_counter() - began
        if elapsed < duration_s:
            mouse.move_to(path(elapsed / duration_s))


def _confirm_arrival(target: Point, mouse: MouseBackend) -> Point:
    deadline = time.perf_counter() + ARRIVAL_TIMEOUT_S
    while (position := mouse.position()) != target:
        if time.perf_counter() >= deadline:
            raise ActionError(f"The pointer stopped at {position} instead of {target}")
        time.sleep(ARRIVAL_POLL_S)
    return position
