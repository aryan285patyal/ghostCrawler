"""The one path every Action takes to the real desktop."""

import math
import time
from collections.abc import Callable, Iterator, Sequence
from functools import partial

from ghostcrawler.action_error import ActionError as ActionError  # Also used from here.
from ghostcrawler.actions import (
    Action,
    ActionResult,
    AppAction,
    ClickAction,
    HoldAction,
    MoveAction,
    PressAction,
    TypeAction,
    to_find,
)
from ghostcrawler.app_actions import carry_out_app_action
from ghostcrawler.apps import AppsBackend
from ghostcrawler.backend import MouseBackend, pause, real_mouse
from ghostcrawler.find import FindError
from ghostcrawler.geometry import Area, Point
from ghostcrawler.keyboard import KeyboardBackend, ShortcutKeyboard, real_keyboard
from ghostcrawler.list_check import check_list
from ghostcrawler.looking import Finder, RecheckingFinder, look_for, target_finder
from ghostcrawler.path import PathError, PointerPath, plan_path
from ghostcrawler.press_check import check_press
from ghostcrawler.settings import (
    AppsSettings,
    Button,
    KeyboardSettings,
    MouseSettings,
)
from ghostcrawler.stopping import GuardedMouse, MouseStopped
from ghostcrawler.tunnel import keep_tunnels_open
from ghostcrawler.typing_plan import typing_plan
from ghostcrawler.window_point import desktop_action
from ghostcrawler.working_window import WorkingWindow

# Windows applies injected input asynchronously, so the pointer can arrive a little late.
ARRIVAL_TIMEOUT_S = 0.1
ARRIVAL_POLL_S = 0.001


def perform(
    action: Action,
    mouse: MouseBackend | None = None,
    settings: MouseSettings = MouseSettings(),
    keyboard: KeyboardBackend | None = None,
    keyboard_settings: KeyboardSettings = KeyboardSettings(),
    finder: Finder | None = None,
    apps: AppsBackend | None = None,
    apps_settings: AppsSettings = AppsSettings(),
) -> ActionResult:
    """Carry out an Action, on the real mouse, keyboard and Apps unless given others.

    Anything the Action leaves out comes from the settings. What it names instead of a point is
    looked for with finder, or else with a model on this PC.
    Failures come back in the result rather than being raised.
    Raises MouseStopped if the user presses Esc, or moves the mouse by hand once it has been
    used, which is after any wait before the Action, and includes looking for something.
    """
    began = time.perf_counter()
    try:
        guarded = GuardedMouse(mouse or real_mouse())
    except OSError as failure:
        took_s = time.perf_counter() - began
        return ActionResult(ok=False, start=None, end=None, duration_s=took_s, error=str(failure))
    working = WorkingWindow(apps, apps_settings)
    return perform_guarded(
        action, guarded, settings, keyboard, keyboard_settings, finder, working
    )


def perform_guarded(
    action: Action,
    mouse: GuardedMouse,
    settings: MouseSettings = MouseSettings(),
    keyboard: KeyboardBackend | None = None,
    keyboard_settings: KeyboardSettings = KeyboardSettings(),
    finder: Finder | None = None,
    working: WorkingWindow | None = None,
) -> ActionResult:
    """`perform` for a mouse that is used for more than one Action, so that no stop is missed.

    The Working window lasts for as long as the same working is given.
    """
    working = working or WorkingWindow()
    began = time.perf_counter()
    waited_s = looked_s = 0.0
    typed = 0
    start = end = None
    error = note = None
    try:
        mouse.check()
        mouse.start_action()
        settings = action.settings_with(settings)
        waits: MouseSettings | KeyboardSettings = settings
        if isinstance(action, TypeAction | PressAction):
            waits = keyboard_settings = action.settings_with(keyboard_settings)
            keyboard = keyboard or real_keyboard()
        elif isinstance(action, AppAction):
            waits = action.settings_with(MouseSettings(wait_before_s=0, wait_after_s=0))
        start = mouse.position()
        if action.target:
            # Before waiting, because there is no point in waiting to be refused.
            _require_on_a_monitor(action.target, mouse.monitors())
        if waits.wait_before_s:
            waited_s += _wait(waits.wait_before_s, mouse)
            start = mouse.position()
        mouse.use_from(start)
        if not isinstance(action, AppAction):
            working.bring_to_front(mouse)
        recheck: Callable[[], None] | None = None
        if wanted := to_find(action):
            looked = time.perf_counter()
            try:
                found, note = look_for(*wanted, finder or target_finder(), mouse)
            finally:
                looked_s = time.perf_counter() - looked
            action = action.model_copy(
                update={"x": found.x, "y": found.y, "find": None, "monitor": None}
            )
            start = mouse.position()
            working.bring_to_front(mouse)  # Again, because looking can take many seconds.
            if isinstance(finder, RecheckingFinder):
                def confirm() -> None:
                    nonlocal looked_s
                    assert wanted and finder
                    began_check = time.perf_counter()
                    try:
                        checked, _ = look_for(*wanted, finder, mouse)
                        if checked != found:
                            raise FindError("The target moved while the pointer approached it")
                    finally:
                        looked_s += time.perf_counter() - began_check

                recheck = confirm
        if isinstance(action, MoveAction | ClickAction):
            action = desktop_action(action, working)
        if isinstance(action, TypeAction):
            assert keyboard
            for typed in _type_out(action, keyboard_settings, keyboard, mouse, working):
                pass
        elif isinstance(action, PressAction):
            if not isinstance(keyboard, ShortcutKeyboard):
                raise ActionError("This keyboard backend does not support Press Actions")
            keys = tuple(action.keys.split("+"))
            for _ in range(action.times):
                mouse.check()
                working.require_in_front()
                keyboard.press_chord(keys)
        elif isinstance(action, AppAction):
            note = carry_out_app_action(action, working, mouse)
        else:
            _carry_out(action, start, mouse, settings, working, recheck)
        mouse.check()
        end = action.target or start
        if waits.wait_after_s:
            waited_s += _wait(waits.wait_after_s, mouse)
    except (ActionError, FindError, OSError) as failure:
        error = ". ".join(filter(None, [working.to_show(str(failure)), note]))
        end = mouse.position_if_readable()
    return ActionResult(
        ok=error is None,
        start=start,
        end=end,
        duration_s=time.perf_counter() - began - waited_s - looked_s,
        waited_s=waited_s,
        looked_s=looked_s,
        typed_characters=typed,
        error=error,
        note=note,
    )


def _wait(seconds: float, mouse: GuardedMouse) -> float:
    """Wait, and return how long that really took."""
    began = time.perf_counter()
    mouse.wait(seconds)
    return time.perf_counter() - began


def perform_all(
    actions: Sequence[Action],
    mouse: MouseBackend | None = None,
    settings: MouseSettings = MouseSettings(),
    keyboard: KeyboardBackend | None = None,
    keyboard_settings: KeyboardSettings = KeyboardSettings(),
    finder: Finder | None = None,
    apps: AppsBackend | None = None,
    apps_settings: AppsSettings = AppsSettings(),
) -> Iterator[ActionResult]:
    """Carry out Actions in order, giving each result as it comes and stopping at a failure.

    Loop over it: each Action is carried out only when its result is asked for.
    Every target and App and the order are checked first, so that a target on no monitor, an App
    that is unknown, or a Close in an impossible place cannot leave the Actions half done: it
    raises ActionError before anything moves.
    Raises OSError without a mouse. The window of an Open or Switch is the one that the Actions
    after it are carried out in, and is brought to the front again before each.
    Raises MouseStopped if the user presses Esc, or moves the mouse by hand once it has been
    used. That counts between Actions too.
    """
    guarded = GuardedMouse(mouse or real_mouse())
    check_targets(actions, guarded)
    working = WorkingWindow(apps, apps_settings)
    check_list(actions, working)
    with keep_tunnels_open():  # For the next Action that has to look for something.
        for action in actions:
            result = perform_guarded(
                action, guarded, settings, keyboard, keyboard_settings, finder, working
            )
            yield result
            if not result.ok:
                return


def check_targets(actions: Sequence[Action], mouse: MouseBackend | GuardedMouse) -> None:
    """Raise ActionError, naming the Action and with the plain reason as its cause, if any
    target is on no monitor.

    What has yet to be found is not looked for, but the monitor to find it on must be there.
    """
    monitors = mouse.monitors()
    for number, action in enumerate(actions, start=1):
        try:
            if action.target:
                _require_on_a_monitor(action.target, monitors)
        except ActionError as problem:
            raise ActionError(f"Action {number}: x, y: {problem}") from problem
        _, monitor = to_find(action) or (None, None)
        if monitor and monitor > len(monitors):
            reason = ActionError(f"There is no monitor {monitor}. The last one is {len(monitors)}")
            raise ActionError(f"Action {number}: monitor: {reason}") from reason


def _require_on_a_monitor(target: Point, monitors: Sequence[Area]) -> None:
    if not any(target in monitor for monitor in monitors):
        shown = "; ".join(str(monitor) for monitor in monitors)
        raise ActionError(f"{target} is not on any monitor. Monitors cover: {shown}")


def _type_out(
    action: TypeAction,
    settings: KeyboardSettings,
    keyboard: KeyboardBackend,
    mouse: GuardedMouse,
    working: WorkingWindow,
) -> Iterator[int]:
    """Type into the window that is in front now, giving the number of characters so far.

    The mouse never moves: it waits between characters and notices a Stop. Raises ActionError if another window comes in front.
    """
    text = action.text
    if not isinstance(keyboard, ShortcutKeyboard):
        if settings.typos and "typos" in settings.model_fields_set:
            raise ActionError("This keyboard backend cannot correct typos. Set typos to 0")
        settings = settings.model_copy(update={"typos": 0})
    window = keyboard.front_window()
    if window is None:
        raise ActionError("No window is in front to type into")
    working.require_in_front()  # Another may have come just before the window was noted.
    late_s = 0.0
    last: float
    count = 0
    for gap_s, key in typing_plan(text, settings, action.seed):
        if gap_s:
            # Shorter when behind, because every wait lasts a little longer than asked.
            mouse.wait(max(0.0, gap_s - late_s))
            now = time.perf_counter()
            late_s = max(0.0, late_s + now - last - gap_s)
        last = time.perf_counter()
        mouse.check()
        front = keyboard.front_window()
        if front is None or front.id != window.id:
            reason = f'the window "{front.title}" came to the front' if front else (
                "no window is in front any more"
            )
            raise ActionError(f"Typed only {count} of {len(text)} characters, because {reason}")
        if key.character is None:
            assert isinstance(keyboard, ShortcutKeyboard)
            keyboard.press_chord(("backspace",))
        else:
            keyboard.type_character(key.character)
        count = key.typed
        yield count


def _carry_out(
    action: MoveAction | ClickAction | HoldAction,
    start: Point,
    mouse: GuardedMouse,
    settings: MouseSettings,
    working: WorkingWindow,
    recheck: Callable[[], None] | None = None,
) -> None:
    """Returns only once the pointer is confirmed to be on the Action's target, if it has one."""
    if isinstance(action, HoldAction):
        _while_pressed(action.button, mouse, working, lambda: mouse.wait(action.hold_s))
        return
    if action.target:
        # Planned before anything is pressed, because the target may be impossible.
        path = _plan(action, action.target, start, mouse, settings)
        move = partial(_move, action.target, path, mouse, settings)
        if isinstance(action, MoveAction) and action.hold:
            if recheck:
                raise ActionError("A browser target cannot be dragged while it is being checked")
            if working.window:
                check_press(action.target, working.window, working.apps, mouse)
            _while_pressed(action.hold, mouse, working, move)
        else:
            move()
            if recheck:
                recheck()
                if mouse.position() != action.target:
                    raise FindError("The pointer moved while checking the target")
    if isinstance(action, ClickAction):
        _while_pressed(action.button, mouse, working, lambda: mouse.wait(settings.click_hold_s))


def _plan(
    action: MoveAction | ClickAction,
    target: Point,
    start: Point,
    mouse: GuardedMouse,
    settings: MouseSettings,
) -> PointerPath:
    monitors = mouse.monitors()
    _require_on_a_monitor(target, monitors)  # Again, as one may have gone during a wait.
    try:
        return plan_path(start, target, settings, action.seed, monitors, action.figure_at)
    except PathError as problem:
        raise ActionError(str(problem)) from problem


def _move(target: Point, path: PointerPath, mouse: GuardedMouse, settings: MouseSettings) -> None:
    _follow(path, settings.duration_s, settings.sample_rate_hz, mouse)
    if mouse.move_to(target) != target:
        _confirm_arrival(target, mouse)


def _while_pressed(
    button: Button, mouse: GuardedMouse, working: WorkingWindow, act: Callable[[], None]
) -> None:
    """Do something with a button pressed, and release it however that ends."""
    mouse.check()
    if working.window:
        check_press(mouse.position(), working.window, working.apps, mouse)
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


def _release(button: Button, mouse: GuardedMouse) -> None:
    try:
        mouse.release(button)
    except KeyboardInterrupt:  # Ctrl+C was pressed again.
        mouse.release(button)
        raise


def _follow(
    path: PointerPath, duration_s: float, sample_rate_hz: float, mouse: GuardedMouse
) -> None:
    """Update the pointer until duration_s is up, stopping just short of the target.

    Each point comes from the time that has really passed, so a late update catches up.
    """
    began = time.perf_counter()
    elapsed = 0.0
    while elapsed < duration_s:
        next_update = (math.floor(elapsed * sample_rate_hz) + 1) / sample_rate_hz
        pause(min(next_update, duration_s) - elapsed, mouse.check)
        elapsed = time.perf_counter() - began
        if elapsed < duration_s:
            mouse.move_to(path(elapsed / duration_s))


def _confirm_arrival(target: Point, mouse: GuardedMouse) -> None:
    deadline = time.perf_counter() + ARRIVAL_TIMEOUT_S
    while (position := mouse.position()) != target:
        mouse.check()
        if time.perf_counter() >= deadline:
            raise ActionError(f"The pointer stopped at {position} instead of {target}")
        time.sleep(ARRIVAL_POLL_S)
