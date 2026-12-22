"""The one path every Action takes to the real desktop."""

import time

from ghostcrawler.actions import ActionResult, MoveAction
from ghostcrawler.backend import MouseBackend, real_mouse
from ghostcrawler.geometry import Point

# Windows applies injected input asynchronously, so the pointer can arrive a little late.
ARRIVAL_TIMEOUT_S = 0.1
ARRIVAL_POLL_S = 0.001


class ActionError(Exception):
    """An Action could not be carried out. The message is shown to the user."""


def perform(action: MoveAction, mouse: MouseBackend | None = None) -> ActionResult:
    """Carry out an Action, on the real mouse unless given another.

    Failures come back in the result rather than being raised.
    """
    began = time.perf_counter()
    start = end = None
    error = None
    try:
        mouse = mouse or real_mouse()
        start = end = mouse.position()
        _move(Point(action.x, action.y), mouse)
    except (ActionError, OSError) as failure:
        error = str(failure)
    if mouse is not None and start is not None:
        try:
            end = mouse.position()
        except OSError as failure:
            end = None
            error = error or str(failure)
    return ActionResult(
        ok=error is None,
        start=start,
        end=end,
        duration_s=time.perf_counter() - began,
        error=error,
    )


def _move(target: Point, mouse: MouseBackend) -> None:
    monitors = mouse.monitors()
    if not any(target in monitor for monitor in monitors):
        shown = "; ".join(str(monitor) for monitor in monitors)
        raise ActionError(
            f"({target.x}, {target.y}) is not on any monitor. Monitors cover: {shown}"
        )
    mouse.move_to(target)
    _confirm_arrival(target, mouse)


def _confirm_arrival(target: Point, mouse: MouseBackend) -> None:
    deadline = time.perf_counter() + ARRIVAL_TIMEOUT_S
    while (position := mouse.position()) != target:
        if time.perf_counter() >= deadline:
            raise ActionError(
                f"The pointer stopped at ({position.x}, {position.y}) "
                f"instead of ({target.x}, {target.y})"
            )
        time.sleep(ARRIVAL_POLL_S)
