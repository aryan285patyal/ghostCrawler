"""Running Actions with the GUI out of the way."""

import threading
from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QCoreApplication, Qt, Signal

from ghostcrawler.action_error import RefusedAction
from ghostcrawler.actions import Action, ActionResult
from ghostcrawler.apps import AppsBackend
from ghostcrawler.backend import MouseBackend, StopCheck
from ghostcrawler.geometry import Area, Point
from ghostcrawler.gui.apps_check import AppsCheck
from ghostcrawler.gui.countdown import Countdown
from ghostcrawler.gui.shared import Guard, RunEnd, Runner, WindowControl
from ghostcrawler.keyboard import KeyboardBackend
from ghostcrawler.looking import target_finder
from ghostcrawler.model import ModelSettings
from ghostcrawler.perform import ActionError, check_targets, perform_all
from ghostcrawler.settings import AppsSettings, Button, KeyboardSettings, MouseSettings
from ghostcrawler.settings_file import (
    SettingsFileError,
    load_apps_settings,
    load_keyboard_settings,
    load_model_settings,
    load_settings,
)
from ghostcrawler.stopping import MouseStopped

STOP_ASKED_EVERY_S = 0.05


class ActionRunner(Runner):
    """The real `Runner`."""

    # From the worker thread to the main one, which alone may touch the window.
    _carried_out = Signal(int, object, object)
    _over = Signal(object)

    def __init__(
        self,
        mouse: MouseBackend,
        keyboard: KeyboardBackend,
        guard: Guard,
        window: WindowControl,
        apps: AppsBackend,
    ) -> None:
        super().__init__()
        self._mouse = mouse
        self._keyboard = keyboard
        self._guard = guard
        self._window = window
        self._apps = apps
        self._apps_check = AppsCheck(apps)
        self._apps_check.ended.connect(self._after_check)
        self._countdown = Countdown()
        self._countdown.ended.connect(self._after_countdown)
        self._current: _Run | None = None
        self._worker: threading.Thread | None = None
        self._carried_out.connect(self._report, Qt.ConnectionType.QueuedConnection)
        self._over.connect(self._after_work, Qt.ConnectionType.QueuedConnection)
        app = QCoreApplication.instance()
        assert app
        app.aboutToQuit.connect(self._stop_at_once)

    def run(self, actions: Sequence[Action], countdown_s: float) -> None:
        run = _Run(list(actions), countdown_s, _StoppableMouse(self._mouse))
        self._guard.begin("a run", run.mouse.ask_to_stop)
        self._current = run
        self.started.emit()
        try:
            run.mouse.forget_escape()
            early_end = _refused_target(run.actions, run.mouse)
            if not early_end:
                self._apps_check.start(
                    run.actions, run.mouse.check, run.mouse.ask_to_stop, self._window.dialog_parent
                )
        except Exception as problem:
            early_end = _failure(problem)
        if early_end:
            self._end(early_end)

    def _after_check(self, why: Exception | None) -> None:
        run = self._current
        assert run
        try:
            if why:
                raise why
            run.settings, run.keyboard_settings = load_settings(), load_keyboard_settings()
            run.apps_settings = load_apps_settings()
            run.model = load_model_settings()
            self._window.minimise()
            self._countdown.start(run.countdown_s, run.mouse.check)
        except MouseStopped as stop:
            self._end(RunEnd("cancelled", str(stop)))
        except Exception as problem:
            self._end(_failure(problem))

    def _stop_at_once(self) -> None:
        """The GUI is ending. Python would wait for the worker, which must not go on with the
        list, nor outlive this runner."""
        if self._current:
            self._current.mouse.ask_to_stop()
        if self._worker:
            self._worker.join()

    def _after_countdown(self, why: Exception | None) -> None:
        assert self._current
        try:
            if why:
                raise why
            worker = threading.Thread(target=self._work, args=(self._current,), name="run")
            worker.start()
            self._worker = worker
        except MouseStopped as stop:
            self._end(RunEnd("cancelled", str(stop)))
        except Exception as problem:
            self._end(_failure(problem))

    def _work(self, run: "_Run") -> None:
        """In a thread of its own: carry everything out, and say how that ended."""
        self._over.emit(self._carry_out(run))

    def _carry_out(self, run: "_Run") -> RunEnd:
        done = 0
        try:
            # Again, because a monitor may have gone during the countdown.
            if refused := _refused_target(run.actions, run.mouse):
                return refused
            results = perform_all(
                run.actions,
                run.mouse,
                run.settings,
                self._keyboard,
                run.keyboard_settings,
                target_finder(run.model),
                apps=self._apps,
                apps_settings=run.apps_settings,
            )
            for number, result in enumerate(results, start=1):
                self._hand_over(number, result, run.mouse)
                if not result.ok:
                    return RunEnd("failed", result.error or "No reason was given", number)
                done = number
        except MouseStopped as stop:
            return RunEnd("stopped", str(stop), done + 1)
        except Exception as problem:
            return _failure(problem, done + 1)
        return RunEnd("finished")

    def _hand_over(self, number: int, result: ActionResult, mouse: "_StoppableMouse") -> None:
        """Wait until the main thread has reported a result, so that it is before the next Action.

        Not if asked to stop, because the main thread may then be waiting for this one. No other
        Action follows in that case, and results still arrive before the end does.
        """
        reported = threading.Event()
        self._carried_out.emit(number, result, reported)
        while not reported.wait(STOP_ASKED_EVERY_S) and not mouse.stop_asked:
            pass

    def _report(self, number: int, result: ActionResult, reported: threading.Event) -> None:
        try:
            self.result.emit(number, result)
        finally:
            reported.set()

    def _after_work(self, end: RunEnd) -> None:
        # Saying so was the last thing it did, so this takes no time. It must not outlive
        # this runner, which would then be destroyed in the wrong thread.
        assert self._worker
        self._worker.join()
        self._worker = None
        self._end(end)

    def _end(self, end: RunEnd) -> None:
        self._current = None
        try:
            self._window.bring_back()
        finally:
            self._guard.end()
            self.ended.emit(end)


@dataclass
class _Run:
    """What is being run. The settings are read once, when it starts."""

    actions: list[Action]
    countdown_s: float
    mouse: "_StoppableMouse"
    settings: MouseSettings = MouseSettings()
    keyboard_settings: KeyboardSettings = KeyboardSettings()
    apps_settings: AppsSettings = AppsSettings()
    model: ModelSettings = ModelSettings()


class _StoppableMouse:
    """A mouse that can also be stopped by the GUI, for the countdown and the Actions after it.

    An Esc is remembered for the rest of the run. `perform_all` forgets any from before it
    began, which would lose one that is pressed just as the countdown ends.
    """

    def __init__(self, mouse: MouseBackend) -> None:
        self._mouse = mouse
        self._escaped = False
        self._stop_asked = threading.Event()

    @property
    def stop_asked(self) -> bool:
        return self._stop_asked.is_set()

    def ask_to_stop(self) -> None:
        """From any thread. The next time it is asked about Esc, everything ends."""
        self._stop_asked.set()

    def forget_escape(self) -> None:
        """Ignore an Esc from before now, which was not meant for this run."""
        self._mouse.escape_pressed()

    def check(self) -> None:
        """Raise MouseStopped if Esc was pressed or it was asked to stop."""
        if self.escape_pressed():
            raise MouseStopped("Esc was pressed")

    def escape_pressed(self) -> bool:
        """Raises MouseStopped itself if asked to stop, so that the reason given is the true one."""
        if self.stop_asked:
            raise MouseStopped("GhostCrawler was asked to stop")
        self._escaped = self._mouse.escape_pressed() or self._escaped
        return self._escaped

    def monitors(self) -> Sequence[Area]:
        return self._mouse.monitors()

    def position(self) -> Point:
        return self._mouse.position()

    def move_to(self, target: Point) -> None:
        self._mouse.move_to(target)

    def press(self, button: Button) -> None:
        self._mouse.press(button)

    def release(self, button: Button) -> None:
        self._mouse.release(button)

    def wait(self, seconds: float, check: StopCheck) -> None:
        self._mouse.wait(seconds, check)


def _refused_target(actions: Sequence[Action], mouse: MouseBackend) -> RunEnd | None:
    """The end of the run if a target is on no monitor. Raises OSError without a mouse."""
    for number, action in enumerate(actions, start=1):
        try:
            check_targets([action], mouse)
        except ActionError as problem:
            return RunEnd("failed", _words(problem), number)
    return None


def _failure(problem: Exception, number: int | None = None) -> RunEnd:
    """number is the Action that was going on, if any."""
    if isinstance(problem, RefusedAction):
        return RunEnd("failed", problem.reason, problem.number)
    if isinstance(problem, (ActionError, OSError, SettingsFileError)):
        # Inside an Action these come in its result, so no Action is to blame for this one.
        return RunEnd("failed", _words(problem) or type(problem).__name__)
    # Without its message, which could have some of the text to type in it.
    return RunEnd("failed", f"Unexpected error: {type(problem).__name__}", number)


def _words(problem: Exception) -> str:
    """What is wrong. `check_targets` puts "Action N" before it, which only `RunEnd.number` has."""
    return str(problem.__cause__ or problem) if isinstance(problem, ActionError) else str(problem)
