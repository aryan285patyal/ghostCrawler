import gc
import threading
import time
from collections.abc import Callable, Iterator

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QSpinBox, QTreeWidget, QWidget

from ghostcrawler import (
    Action,
    ActionResult,
    Area,
    ClickAction,
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    HoldAction,
    ModelSettings,
    MoveAction,
    Point,
    TypeAction,
)
from ghostcrawler.backend import StopCheck
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.countdown import Countdown
from ghostcrawler.gui.runner import ActionRunner
from ghostcrawler.gui.shared import Busy, Guard, RunEnd, WindowControl
from ghostcrawler.gui.window import MainWindow
from ghostcrawler.looking import Finder
from ghostcrawler.settings import Button
from ghostcrawler.settings_file import save_setting, settings_path


class Desk(FakeMouseBackend):
    """A mouse whose user can press Esc or push it at any time, or just as something happens."""

    def __init__(self) -> None:
        super().__init__(start=Point(500, 500))
        self.escaped = False
        self.takes_time = False
        """Whether a wait goes on until something ends it, rather than taking no time."""
        self.when: dict[int, Callable[[], None]] = {}
        """What the user does, by how many inputs there have been."""

    def push(self) -> None:
        self._position = Point(self._position.x + 300, self._position.y)

    def escape(self) -> None:
        self.escaped = True

    def escape_pressed(self) -> bool:
        pressed, self.escaped = self.escaped, False
        return pressed

    def release(self, button: Button) -> None:
        super().release(button)
        self.when.get(len(self.calls), lambda: None)()

    def wait(self, seconds: float, check: StopCheck) -> None:
        self.calls.append(("wait", seconds))
        self.when.get(len(self.calls), lambda: None)()
        check()
        deadline = time.perf_counter() + 5
        while self.takes_time and time.perf_counter() < deadline:
            time.sleep(0.001)
            check()


class Run:
    """The real runner with a window, and everything it reported, in order."""

    def __init__(self, mouse: Desk, keyboard: FakeKeyboardBackend, guard: Guard) -> None:
        self.mouse = mouse
        self.guard = guard
        self.window = QWidget()
        self.window.show()
        self.control = WatchedControl(self.window)
        self.runner = ActionRunner(mouse, keyboard, guard, self.control, FakeAppsBackend())
        self.reports: list[str | tuple[int, ActionResult] | RunEnd] = []
        self.calls_by_result: list[int] = []
        """How many inputs there had been when each result came."""
        self.at_the_end: list[tuple[bool, bool, bool]] = []
        """Whether the window was back, the countdown gone and the guard free by then."""
        self.runner.started.connect(lambda: self.reports.append("started"))
        self.runner.result.connect(self._note_result)
        self.runner.ended.connect(self._note_end)

    def _note_result(self, number: int, result: ActionResult) -> None:
        time.sleep(0.02)  # Long enough for the next Action, if it did not wait for this.
        self.calls_by_result.append(len(self.mouse.calls))
        self.reports.append((number, result))

    def _note_end(self, end: RunEnd) -> None:
        self.at_the_end.append((self.window_shows, not self.counting, not self.guard.refusal))
        self.reports.append(end)

    @property
    def window_shows(self) -> bool:
        return self.window.isVisible() and not self.window.isMinimized()

    @property
    def counting(self) -> bool:
        return any(isinstance(w, Countdown) and w.isVisible() for w in QApplication.topLevelWidgets())

    def start(self, *actions: Action, countdown_s: float = 0) -> None:
        self.runner.run(actions, countdown_s)

    def wait_for_end(self) -> RunEnd:
        """How it ended, having checked that it kept to what `Runner` promises."""
        wait_for(lambda: self.at_the_end)
        QTest.qWait(30)  # In case it ends twice.
        assert self.at_the_end == [(True, True, True)]
        end = self.reports[-1]
        assert isinstance(end, RunEnd)
        assert self.reports[0] == "started" and self.reports.count("started") == 1
        return end

    @property
    def results(self) -> list[tuple[int, bool]]:
        return [(r[0], r[1].ok) for r in self.reports if isinstance(r, tuple)]


class WatchedControl(WindowControl):
    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.used: list[tuple[str, bool]] = []
        """What was asked of the window, and whether that was in the main thread."""

    def _note(self, what: str) -> None:
        self.used.append((what, threading.current_thread() is threading.main_thread()))

    def minimise(self) -> None:
        self._note("minimise")
        super().minimise()

    def bring_back(self) -> None:
        self._note("bring back")
        super().bring_back()


def wait_for(happened: Callable[[], object]) -> None:
    deadline = time.perf_counter() + 5
    while not happened():
        assert time.perf_counter() < deadline, "It never happened"
        QTest.qWait(1)


@pytest.fixture
def mouse() -> Desk:
    return Desk()


@pytest.fixture
def run(mouse: Desk, keyboard: FakeKeyboardBackend, guard: Guard) -> Iterator[Run]:
    run = Run(mouse, keyboard, guard)
    yield run
    guard.stop()  # In case the test failed half-way.


def test_a_list_is_carried_out_in_order_and_each_result_comes_before_the_next_action(
    run: Run, mouse: Desk, keyboard: FakeKeyboardBackend
) -> None:
    run.start(
        MoveAction(x=10, y=20, duration_s=0), ClickAction(button="right"), TypeAction(text="hi")
    )

    assert run.wait_for_end() == RunEnd("finished")
    assert run.results == [(1, True), (2, True), (3, True)]
    assert mouse.calls[0] == ("move", Point(10, 20)) and mouse.calls[1] == ("press", "right")
    assert keyboard.typed == ["h", "i"]
    # The Move is one input, and the Click a press, a wait and a release.
    assert run.calls_by_result[:2] == [1, 4]


def test_a_failure_has_its_actions_number_and_ends_the_list(
    run: Run, keyboard: FakeKeyboardBackend, mouse: Desk
) -> None:
    keyboard.window = None

    run.start(HoldAction(hold_s=0.1), TypeAction(text="hunter2"), ClickAction())

    assert run.wait_for_end() == RunEnd("failed", "No window is in front to type into", 2)
    assert run.results == [(1, True), (2, False)]
    assert len(mouse.calls) == 3  # Only the Hold.


@pytest.mark.parametrize(
    "act, reason", [(Desk.escape, "Esc was pressed"), (Desk.push, "the mouse was moved by hand")]
)
def test_a_stop_during_an_action_is_told_apart_from_a_failure(
    run: Run, mouse: Desk, act: Callable[[Desk], None], reason: str
) -> None:
    mouse.when[5] = lambda: act(mouse)  # While the second Click is pressed.

    run.start(ClickAction(), ClickAction(), ClickAction())

    assert run.wait_for_end() == RunEnd("stopped", reason, 2)
    assert run.results == [(1, True)]
    assert len(mouse.calls) == 6 and mouse.calls[-1] == ("release", "left")


@pytest.mark.parametrize(
    "act, reason", [(Desk.escape, "Esc was pressed"), (Desk.push, "the mouse was moved by hand")]
)
def test_a_stop_between_two_actions_counts_as_in_the_next(
    run: Run, mouse: Desk, act: Callable[[Desk], None], reason: str
) -> None:
    run.runner.result.connect(lambda number, _: act(mouse) if number == 1 else None)

    run.start(ClickAction(), MoveAction(x=1, y=2), ClickAction())

    assert run.wait_for_end() == RunEnd("stopped", reason, 2)
    assert run.results == [(1, True)] and mouse.moves == []


def test_esc_cancels_the_countdown_and_nothing_is_done(
    run: Run, mouse: Desk, keyboard: FakeKeyboardBackend
) -> None:
    run.start(MoveAction(x=1, y=2), TypeAction(text="hi"), countdown_s=60)
    wait_for(lambda: run.counting)
    assert not run.window_shows
    mouse.escape()

    assert run.wait_for_end() == RunEnd("cancelled", "Esc was pressed")
    assert mouse.calls == [] and keyboard.typed == [] and run.results == []


def test_an_esc_from_before_the_run_is_ignored(run: Run, mouse: Desk) -> None:
    mouse.escape()

    run.start(ClickAction(), countdown_s=0.05)

    assert run.wait_for_end().how == "finished"


def test_an_esc_just_as_the_countdown_ends_is_not_lost(
    run: Run, mouse: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    hide = Countdown.hide

    def hide_and_escape(countdown: Countdown) -> None:
        hide(countdown)
        mouse.escape()

    monkeypatch.setattr(Countdown, "hide", hide_and_escape)

    run.start(ClickAction())

    assert run.wait_for_end() == RunEnd("stopped", "Esc was pressed", 1)
    assert mouse.calls == []


def test_moving_the_mouse_during_the_countdown_changes_nothing(run: Run, mouse: Desk) -> None:
    run.start(ClickAction(), countdown_s=0.2)
    assert run.counting
    while run.counting:
        mouse.push()
        QTest.qWait(5)

    assert run.wait_for_end() == RunEnd("finished")
    assert len(mouse.calls) == 3


def test_the_countdown_is_gone_before_the_first_action(
    run: Run, mouse: Desk, keyboard: FakeKeyboardBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[str] = []
    hide = Countdown.hide

    def note_hide(countdown: Countdown) -> None:
        hide(countdown)
        events.append("hidden" if not run.counting else "still there")

    monkeypatch.setattr(Countdown, "hide", note_hide)
    mouse.when[2] = lambda: events.append("click")

    run.start(ClickAction(), countdown_s=0.05)
    assert run.counting

    run.wait_for_end()
    assert events == ["hidden", "click"]


def test_a_target_on_no_monitor_is_refused_before_the_window_goes_away(
    run: Run, mouse: Desk
) -> None:
    run.start(ClickAction(), MoveAction(x=5000, y=5), countdown_s=60)

    end = run.wait_for_end()
    assert (end.how, end.number) == ("failed", 2)
    assert "(5000, 5) is not on any monitor" in end.reason and "Action" not in end.reason
    assert ("minimise", True) not in run.control.used
    assert mouse.calls == [] and run.results == []


def test_a_monitor_to_look_at_that_is_not_there_is_refused_too(run: Run, mouse: Desk) -> None:
    run.start(ClickAction(), ClickAction(find="x", monitor=9), countdown_s=60)

    end = run.wait_for_end()
    assert (end.how, end.number) == ("failed", 2)
    assert "There is no monitor 9" in end.reason and "Action" not in end.reason
    assert mouse.calls == []


def test_a_monitor_that_goes_during_the_countdown_is_noticed(run: Run, mouse: Desk) -> None:
    run.start(ClickAction(), MoveAction(x=1500, y=5), countdown_s=0.1)
    mouse._monitors = (Area(0, 0, 1000, 1000),)

    end = run.wait_for_end()
    assert (end.how, end.number) == ("failed", 2)
    assert mouse.calls == [] and run.results == []


def test_a_damaged_settings_file_is_reported(run: Run, mouse: Desk) -> None:
    settings_path().parent.mkdir(parents=True)
    settings_path().write_text("[mouse", encoding="utf-8")

    run.start(ClickAction())

    end = run.wait_for_end()
    assert (end.how, end.number) == ("failed", None)
    assert "settings file" in end.reason
    assert mouse.calls == []


@pytest.mark.parametrize("missing_from", ["the start", "the countdown"])
def test_a_missing_mouse_is_reported(
    run: Run, monkeypatch: pytest.MonkeyPatch, missing_from: str
) -> None:
    def fail(_: Desk) -> bool:
        raise OSError("There is no mouse")

    if missing_from == "the start":
        monkeypatch.setattr(Desk, "monitors", fail)
    run.start(MoveAction(x=1, y=2), countdown_s=0.05)
    if missing_from == "the countdown":
        monkeypatch.setattr(Desk, "escape_pressed", fail)

    assert run.wait_for_end() == RunEnd("failed", "There is no mouse")


def test_the_saved_settings_are_used(run: Run, mouse: Desk) -> None:
    save_setting("mouse.click_hold_s", "0.75")
    save_setting("keyboard.wait_before_s", "1.5")

    run.start(ClickAction(), TypeAction(text="a"))

    assert run.wait_for_end().how == "finished"
    assert ("wait", 0.75) in mouse.calls and ("wait", 1.5) in mouse.calls


def test_the_saved_model_finds_what_an_action_names(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    used: list[ModelSettings] = []

    def finder_for(model: ModelSettings) -> Finder:
        used.append(model)
        return lambda *_: Point(40, 50)

    monkeypatch.setattr("ghostcrawler.gui.runner.target_finder", finder_for)
    save_setting("model.ssh_host", "ubuntu-pc")

    run.start(MoveAction(find="the Search button", duration_s=0))

    assert run.wait_for_end().how == "finished"
    assert used == [ModelSettings(ssh_host="ubuntu-pc")]
    assert run.mouse.moves == [Point(40, 50)]


def test_an_unexpected_error_is_reported_without_what_was_being_typed(
    run: Run, keyboard: FakeKeyboardBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(character: str) -> None:
        raise ValueError(f"cannot type {character} of hunter2")

    monkeypatch.setattr(keyboard, "type_character", fail)

    run.start(ClickAction(), TypeAction(text="hunter2"))

    assert run.wait_for_end() == RunEnd("failed", "Unexpected error: ValueError", 2)


def test_an_unexpected_error_before_the_countdown_is_reported(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> None:
        raise RuntimeError("no")

    monkeypatch.setattr(run.control, "minimise", fail)

    run.start(ClickAction())

    assert run.wait_for_end() == RunEnd("failed", "Unexpected error: RuntimeError")


def test_the_window_is_only_touched_from_the_main_thread(run: Run) -> None:
    threads: list[threading.Thread] = []
    for signal in (run.runner.started, run.runner.result, run.runner.ended, run.guard.changed):
        signal.connect(lambda *_: threads.append(threading.current_thread()))

    run.start(ClickAction())

    run.wait_for_end()
    assert run.control.used == [("minimise", True), ("bring back", True)]
    assert set(threads) == {threading.main_thread()} and len(threads) == 5


def test_qt_objects_are_never_destroyed_in_the_worker(run: Run, mouse: Desk) -> None:
    """Qt crashes or hangs at random if one is, by garbage collection or a last reference."""
    collected_in: set[str] = set()
    workers: list[threading.Thread] = []
    alive_at_the_end: list[bool] = []

    def note(phase: str, _: dict[str, int]) -> None:
        collected_in.add(threading.current_thread().name)

    def make_garbage() -> None:
        workers.append(threading.current_thread())
        _ = [[] for _ in range(100_000)]

    mouse.when[2] = make_garbage
    run.runner.ended.connect(lambda: alive_at_the_end.append(workers[0].is_alive()))
    gc.callbacks.append(note)
    try:
        run.start(ClickAction())
        run.wait_for_end()
    finally:
        gc.callbacks.remove(note)

    assert "run" not in collected_in and workers[0].name == "run"
    assert alive_at_the_end == [False]
    assert not gc.isenabled(), "The runner turned on what the whole GUI needs to be off"


def test_only_one_run_goes_on_at_a_time(run: Run, mouse: Desk) -> None:
    run.start(ClickAction(), countdown_s=0.1)
    with pytest.raises(Busy, match="a run is going on"):
        run.start(MoveAction(x=1, y=2))

    assert run.wait_for_end().how == "finished"
    assert mouse.moves == []


def test_another_run_can_follow(run: Run, mouse: Desk) -> None:
    run.start(ClickAction(), countdown_s=60)
    mouse.escape()
    run.wait_for_end()
    run.at_the_end.clear()
    run.reports.clear()

    run.start(ClickAction())

    assert run.wait_for_end() == RunEnd("finished")


ASKED = "GhostCrawler was asked to stop"


def test_asking_the_guard_to_stop_during_a_hold_releases_the_button_first(
    run: Run, mouse: Desk
) -> None:
    mouse.takes_time = True
    calls_at_the_end: list[int] = []
    run.guard.changed.connect(lambda: calls_at_the_end.append(len(mouse.calls)))

    run.start(HoldAction(button="right", hold_s=60), ClickAction())
    wait_for(lambda: len(mouse.calls) == 2)
    run.guard.stop()
    run.guard.stop()

    assert run.wait_for_end() == RunEnd("stopped", ASKED, 1)
    assert mouse.calls == [("press", "right"), ("wait", 60), ("release", "right")]
    assert calls_at_the_end == [0, 3]


def test_asking_the_guard_to_stop_ends_the_countdown(run: Run, mouse: Desk) -> None:
    run.start(ClickAction(), countdown_s=60)
    run.guard.stop()

    assert run.wait_for_end() == RunEnd("cancelled", ASKED)
    assert mouse.calls == []


def test_a_stop_asked_for_as_the_run_begins_is_not_lost(run: Run, mouse: Desk) -> None:
    run.guard.changed.connect(run.guard.stop)

    run.start(ClickAction())

    assert run.wait_for_end() == RunEnd("cancelled", ASKED)
    assert mouse.calls == []


def test_a_failure_without_any_words_still_has_a_reason(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_: Desk, button: Button) -> None:
        raise OSError

    monkeypatch.setattr(Desk, "press", fail)
    monkeypatch.setattr(Desk, "release", FakeMouseBackend.release)

    run.start(ClickAction())

    end = run.wait_for_end()
    assert (end.how, end.number) == ("failed", 1) and end.reason


def test_a_stop_never_waits_for_a_main_thread_that_is_waiting(run: Run, mouse: Desk) -> None:
    """The main thread may be blocked until the worker ends, as it is when Python exits."""
    still_going: list[bool] = []

    def stop_and_wait() -> None:
        [worker] = [each for each in threading.enumerate() if each.name == "run"]
        run.guard.stop()
        worker.join(timeout=5)
        still_going.append(worker.is_alive())

    # Before its result has been reported, as this is called first.
    run.runner.result.disconnect()
    run.runner.result.connect(stop_and_wait)
    run.runner.result.connect(run._note_result)

    run.start(ClickAction(), ClickAction())

    assert run.wait_for_end() == RunEnd("stopped", ASKED, 2)
    assert still_going == [False] and run.results == [(1, True)]
    assert len(mouse.calls) == 3


def test_a_result_is_waited_for_even_if_it_takes_long_to_show(run: Run, mouse: Desk) -> None:
    run.runner.result.connect(lambda *_: QTest.qWait(150))
    counts: list[int] = []
    run.runner.result.connect(lambda *_: counts.append(len(mouse.calls)))

    run.start(ClickAction(), ClickAction())

    assert run.wait_for_end() == RunEnd("finished")
    assert counts == [3, 6]


def test_closing_the_gui_during_a_hold_stops_it_and_then_closes(
    keyboard: FakeKeyboardBackend,
) -> None:
    mouse = Desk()
    mouse.takes_time = True
    guard = Guard()
    window = MainWindow(guard)
    window.show()
    runner = ActionRunner(mouse, keyboard, guard, WindowControl(window), FakeAppsBackend())
    ends: list[RunEnd] = []
    runner.ended.connect(ends.append)

    runner.run([HoldAction(hold_s=60)], 0)
    wait_for(lambda: len(mouse.calls) == 2)
    window.close()
    assert window.isVisible()
    wait_for(lambda: not window.isVisible())

    assert mouse.calls[-1] == ("release", "left")
    assert ends == [RunEnd("stopped", ASKED, 1)]


class ActionsInGui:
    """The Actions View of the whole GUI, with the real runner behind it."""

    def __init__(self, gui: MainWindow) -> None:
        self.gui = gui
        gui.show()
        [self.view] = gui.findChildren(ActionsView)
        [self.tree] = self.view.findChildren(QTreeWidget)
        [countdown] = [
            each
            for each in self.view.findChildren(QSpinBox)
            if each.accessibleName() == "Countdown"
        ]
        countdown.setValue(0)

    def load(self, *actions: Action) -> None:
        self.view._actions.load(actions)

    def run(self, button: str) -> None:
        """Press it, and wait until it can be pressed again."""
        [found] = [b for b in self.view.findChildren(QPushButton) if b.text() == button]
        found.click()
        wait_for(found.isEnabled)

    @property
    def results(self) -> list[str]:
        rows = [self.tree.topLevelItem(row) for row in range(self.tree.topLevelItemCount())]
        return [row.text(2) for row in rows if row]


def test_a_list_is_run_from_the_actions_view(
    gui: MainWindow, mouse: Desk, keyboard: FakeKeyboardBackend
) -> None:
    actions = ActionsInGui(gui)
    actions.load(ClickAction(), TypeAction(text="hi"), ClickAction())
    mouse.when[3] = lambda: setattr(keyboard, "window", None)

    actions.run("Run all")

    first, second, third = actions.results
    assert first.startswith("Done")
    assert second == "Failed: No window is in front to type into"
    assert third == "Not reached"
    assert gui.isVisible() and not gui.isMinimized()


def test_a_refused_target_is_named_by_its_number_in_the_whole_list_only(gui: MainWindow) -> None:
    actions = ActionsInGui(gui)
    actions.load(ClickAction(), MoveAction(x=5000, y=5))
    actions.tree.setCurrentIndex(actions.tree.model().index(1, 0))

    actions.run("Run selected")

    shown = " ".join(label.text() for label in actions.view.findChildren(QLabel))
    assert "Action 2" in shown and "(5000, 5) is not on any monitor" in shown
    assert "Action 1" not in shown and "Action 1" not in actions.results[1]
