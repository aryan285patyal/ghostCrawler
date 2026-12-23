"""The one path every Action takes to the real desktop."""

import math
import time
from collections.abc import Callable, Iterator, Sequence
from functools import partial

from ghostcrawler.actions import Action, ActionResult, ClickAction, HoldAction, MoveAction
from ghostcrawler.backend import MouseBackend, pause, real_mouse
from ghostcrawler.geometry import Area, Point
from ghostcrawler.path import PathError, PointerPath, plan_path
from ghostcrawler.settings import Button, MouseSettings
from ghostcrawler.stopping import MouseStopped, StopWatch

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
    Raises MouseStopped if the user presses Esc or moves the mouse by hand.
    """
    began = time.perf_counter()
    try:
        mouse = mouse or real_mouse()
        stop = StopWatch(mouse)
    except OSError as failure:
        took_s = time.perf_counter() - began
        return ActionResult(ok=False, start=None, end=None, duration_s=took_s, error=str(failure))
    return _perform(action, mouse, stop, settings)


def _perform(
    action: Action, mouse: MouseBackend, stop: StopWatch, settings: MouseSettings
) -> ActionResult:
    began = time.perf_counter()
    waited_s = 0.0
    start = end = None
    error = None
    try:
        stop.check()
        settings = action.settings_with(settings)
        start = mouse.position()
        if action.target:
            # Before waiting, because there is no point in waiting to be refused.
            _require_on_a_monitor(action.target, mouse.monitors())
        if settings.wait_before_s:
            waited_s += _wait(settings.wait_before_s, mouse, stop)
            start = mouse.position()
        stop.use_from(start)
        _carry_out(action, start, mouse, stop, settings)
        end = action.target or start
        if settings.wait_after_s:
            waited_s += _wait(settings.wait_after_s, mouse, stop)
    except (ActionError, OSError) as failure:
        error = str(failure)
        end = _position_if_readable(mouse)
    return ActionResult(
        ok=error is None,
        start=start,
        end=end,
        duration_s=time.perf_counter() - began - waited_s,
        waited_s=waited_s,
        error=error,
    )


def _wait(seconds: float, mouse: MouseBackend, stop: StopWatch) -> float:
    """Wait, and return how long that really took."""
    began = time.perf_counter()
    mouse.wait(seconds, stop.check)
    return time.perf_counter() - began


def perform_all(
    actions: Sequence[Action],
    mouse: MouseBackend | None = None,
    settings: MouseSettings = MouseSettings(),
) -> Iterator[ActionResult]:
    """Carry out Actions in order, giving each result as it comes and stopping at a failure.

    Loop over it: each Action is carried out only when its result is asked for.
    Every target is checked first, so that one that is on no monitor cannot leave the Actions
    half done: it raises ActionError before anything moves. Raises OSError without a mouse.
    Raises MouseStopped if the user presses Esc, or moves the mouse by hand once it has been
    used. That counts between Actions too.
    """
    mouse = mouse or real_mouse()
    check_targets(actions, mouse)
    stop = StopWatch(mouse)
    for action in actions:
        result = _perform(action, mouse, stop, settings)
        yield result
        if not result.ok:
            return


def check_targets(actions: Sequence[Action], mouse: MouseBackend) -> None:
    """Raise ActionError, naming the Action, if any target is on no monitor."""
    monitors = mouse.monitors()
    for number, action in enumerate(actions, start=1):
        try:
            if action.target:
                _require_on_a_monitor(action.target, monitors)
        except ActionError as problem:
            raise ActionError(f"Action {number}: x, y: {problem}") from problem


def _require_on_a_monitor(target: Point, monitors: Sequence[Area]) -> None:
    if not any(target in monitor for monitor in monitors):
        shown = "; ".join(str(monitor) for monitor in monitors)
        raise ActionError(f"{target} is not on any monitor. Monitors cover: {shown}")


def _position_if_readable(mouse: MouseBackend) -> Point | None:
    try:
        return mouse.position()
    except OSError:
        return None


def _carry_out(
    action: Action, start: Point, mouse: MouseBackend, stop: StopWatch, settings: MouseSettings
) -> None:
    """Returns only once the pointer is confirmed to be on the Action's target, if it has one."""
    if isinstance(action, HoldAction):
        _while_pressed(action.button, mouse, stop, lambda: mouse.wait(action.hold_s, stop.check))
        return
    if action.target:
        # Planned before anything is pressed, because the target may be impossible.
        path = _plan(action, action.target, start, mouse, settings)
        move = partial(_move, action.target, path, mouse, stop, settings)
        if isinstance(action, MoveAction) and action.hold:
            _while_pressed(action.hold, mouse, stop, move)
        else:
            move()
    if isinstance(action, ClickAction):
        press_time = partial(mouse.wait, settings.click_hold_s, stop.check)
        _while_pressed(action.button, mouse, stop, press_time)


def _plan(
    action: MoveAction | ClickAction,
    target: Point,
    start: Point,
    mouse: MouseBackend,
    settings: MouseSettings,
) -> PointerPath:
    monitors = mouse.monitors()
    _require_on_a_monitor(target, monitors)  # Again, as one may have gone during a wait.
    try:
        return plan_path(start, target, settings, action.seed, monitors, action.figure_at)
    except PathError as problem:
        raise ActionError(str(problem)) from problem


def _move(
    target: Point,
    path: PointerPath,
    mouse: MouseBackend,
    stop: StopWatch,
    settings: MouseSettings,
) -> None:
    _follow(path, settings.duration_s, settings.sample_rate_hz, stop)
    stop.move_to(target)
    _confirm_arrival(target, mouse)


def _while_pressed(
    button: Button, mouse: MouseBackend, stop: StopWatch, act: Callable[[], None]
) -> None:
    """Do something with a button pressed, and release it however that ends."""
    stop.check()
    # Windows would keep the button down even after the program ends, so always release it.
    # Pressing is inside the try because Ctrl+C can arrive just after the press.
    try:
        mouse.press(button)
        act()
    finally:
        try:
            _release(button, mouse)
        except OSError as failure:
            problem = f"The {button} button may still be pressed: {failure}"
            # What was already being raised, if anything, when the release failed.
            if isinstance(failure.__context__, MouseStopped):
                raise MouseStopped(f"{failure.__context__}. {problem}") from failure
            raise ActionError(problem) from failure


def _release(button: Button, mouse: MouseBackend) -> None:
    try:
        mouse.release(button)
    except KeyboardInterrupt:  # Ctrl+C was pressed again.
        mouse.release(button)
        raise


def _follow(
    path: PointerPath, duration_s: float, sample_rate_hz: float, stop: StopWatch
) -> None:
    """Update the pointer until duration_s is up, stopping just short of the target.

    Each point comes from the time that has really passed, so a late update catches up.
    """
    began = time.perf_counter()
    elapsed = 0.0
    while elapsed < duration_s:
        next_update = (math.floor(elapsed * sample_rate_hz) + 1) / sample_rate_hz
        pause(min(next_update, duration_s) - elapsed, stop.check)
        elapsed = time.perf_counter() - began
        if elapsed < duration_s:
            stop.move_to(path(elapsed / duration_s))


def _confirm_arrival(target: Point, mouse: MouseBackend) -> None:
    deadline = time.perf_counter() + ARRIVAL_TIMEOUT_S
    while (position := mouse.position()) != target:
        if time.perf_counter() >= deadline:
            raise ActionError(f"The pointer stopped at {position} instead of {target}")
        time.sleep(ARRIVAL_POLL_S)
