"""Checking the Apps of a list before a run, while Windows takes its time to list them."""

import threading
import time
from collections.abc import Callable, Iterator, Sequence

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton

from ghostcrawler import (
    Action,
    App,
    ClickAction,
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeWindow,
    SwitchAction,
)
from ghostcrawler.gui.countdown import Countdown
from ghostcrawler.gui.runner import ActionRunner
from ghostcrawler.gui.shared import Busy, Guard, RunEnd, WindowControl
from ghostcrawler.gui.window import MainWindow

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
SWITCH, CLICK = SwitchAction(app="Notes"), ClickAction(x=30, y=40, duration_s=0)
ASKED = "GhostCrawler was asked to stop"


class SlowApps(FakeAppsBackend):
    """Windows, listing its Apps only once a test lets it."""

    def __init__(self) -> None:
        super().__init__([NOTES], [FakeWindow(NOTES, "Shopping list")])
        self.may_answer = threading.Event()
        self.asked_in: list[threading.Thread] = []
        self.problem: Exception | None = None

    def apps(self) -> Sequence[App]:
        self.asked_in.append(threading.current_thread())
        assert self.may_answer.wait(10)
        if self.problem:
            raise self.problem
        return super().apps()


class EscapeMouse(FakeMouseBackend):
    escaped = False

    def escape_pressed(self) -> bool:
        pressed, self.escaped = self.escaped, False
        return pressed


@pytest.fixture
def mouse() -> EscapeMouse:
    return EscapeMouse()


@pytest.fixture
def apps() -> Iterator[SlowApps]:
    apps = SlowApps()
    yield apps
    apps.may_answer.set()
    for thread in apps.asked_in:
        thread.join(5)


class Run:
    def __init__(self, mouse: EscapeMouse, keyboard: FakeKeyboardBackend, apps: SlowApps) -> None:
        self.guard = Guard()
        self.window = MainWindow(self.guard)
        self.window.show()
        self.runner = ActionRunner(mouse, keyboard, self.guard, WindowControl(self.window), apps)
        self.ends: list[RunEnd] = []
        self.runner.ended.connect(self.ends.append)

    def start(self, *actions: Action, countdown_s: float = 0) -> None:
        self.runner.run(actions, countdown_s)

    def wait_for_end(self) -> RunEnd:
        wait_for(lambda: self.ends)
        QTest.qWait(50)  # In case it ends twice.
        [end] = self.ends
        assert self.guard.refusal is None and dialog() is None
        self.ends.clear()
        return end


@pytest.fixture
def run(mouse: EscapeMouse, keyboard: FakeKeyboardBackend, apps: SlowApps) -> Run:
    return Run(mouse, keyboard, apps)


def dialog() -> QDialog | None:
    shown = QApplication.activeModalWidget()
    return shown if isinstance(shown, QDialog) else None


def counting() -> bool:
    return any(isinstance(w, Countdown) and w.isVisible() for w in QApplication.topLevelWidgets())


def wait_for(happened: Callable[[], object]) -> None:
    deadline = time.perf_counter() + 5
    while not happened():
        assert time.perf_counter() < deadline, "It never happened"
        QTest.qWait(1)


def test_the_window_stays_and_responds_until_the_apps_are_known(
    run: Run, apps: SlowApps, mouse: EscapeMouse
) -> None:
    run.start(SWITCH, CLICK)

    wait_for(lambda: apps.asked_in)
    assert apps.asked_in[0] is not threading.main_thread()
    assert not run.window.isMinimized() and not counting() and mouse.calls == []
    waiting = dialog()
    assert waiting and "Apps" in " ".join(each.text() for each in waiting.findChildren(QLabel))
    apps.may_answer.set()

    assert run.wait_for_end() == RunEnd("finished")
    assert ("press", "left") in mouse.calls


def cancel(run: Run, mouse: EscapeMouse) -> None:
    waiting = dialog()
    assert waiting
    [button] = waiting.findChildren(QPushButton)
    button.click()


def escape(run: Run, mouse: EscapeMouse) -> None:
    mouse.escaped = True


def stop(run: Run, mouse: EscapeMouse) -> None:
    run.guard.stop()


@pytest.mark.parametrize(
    ("act", "reason"), [(cancel, ASKED), (escape, "Esc was pressed"), (stop, ASKED)]
)
def test_nothing_starts_after_a_cancel(
    run: Run,
    apps: SlowApps,
    mouse: EscapeMouse,
    act: Callable[[Run, EscapeMouse], None],
    reason: str,
) -> None:
    run.start(SWITCH, CLICK)
    wait_for(lambda: apps.asked_in)

    act(run, mouse)

    assert run.wait_for_end() == RunEnd("cancelled", reason)  # Without an answer from Windows.
    apps.may_answer.set()
    apps.asked_in[0].join(5)
    QTest.qWait(100)
    assert run.ends == [] and mouse.calls == [] and not counting()
    assert not run.window.isMinimized() and len(apps.asked_in) == 1


def test_a_stop_just_as_windows_answers_is_not_lost(
    run: Run, apps: SlowApps, mouse: EscapeMouse
) -> None:
    run.start(SWITCH, CLICK)
    wait_for(lambda: apps.asked_in)
    apps.may_answer.set()
    apps.asked_in[0].join(5)

    run.guard.stop()

    assert run.wait_for_end() == RunEnd("cancelled", ASKED)
    assert mouse.calls == []


def test_a_second_run_is_refused_meanwhile_and_works_after_a_cancel(
    run: Run, apps: SlowApps, mouse: EscapeMouse
) -> None:
    run.start(SWITCH, CLICK)
    with pytest.raises(Busy, match="a run is going on"):
        run.start(CLICK)
    run.guard.stop()
    assert run.wait_for_end().how == "cancelled"

    # The first check still waits for Windows. Its answer must not count for this run.
    run.start(SwitchAction(app="Other"), CLICK)
    apps.may_answer.set()

    end = run.wait_for_end()
    assert (end.how, end.number) == ("failed", 1)
    assert 'There is no App called "Other"' in end.reason
    assert mouse.calls == []


def test_closing_the_gui_meanwhile_ends_it_without_waiting_for_windows(
    run: Run, apps: SlowApps, mouse: EscapeMouse
) -> None:
    run.start(SWITCH, CLICK)
    wait_for(lambda: apps.asked_in)

    run.window.close()
    wait_for(lambda: not run.window.isVisible())

    assert run.wait_for_end() == RunEnd("cancelled", ASKED)
    apps.may_answer.set()
    QTest.qWait(50)
    assert mouse.calls == []


@pytest.mark.parametrize(
    ("problem", "reason"),
    [
        (OSError("Windows is busy"), "Windows is busy"),
        (ValueError("hunter2"), "Unexpected error: ValueError"),
    ],
)
def test_a_failure_to_list_them_is_reported(
    run: Run, apps: SlowApps, mouse: EscapeMouse, problem: Exception, reason: str
) -> None:
    apps.problem = problem
    apps.may_answer.set()

    run.start(SWITCH, CLICK)

    assert run.wait_for_end() == RunEnd("failed", reason)
    assert mouse.calls == []


def test_a_list_without_apps_never_asks_for_them(
    run: Run, apps: SlowApps, mouse: EscapeMouse
) -> None:
    run.start(CLICK, countdown_s=0.05)

    assert counting()
    assert run.wait_for_end() == RunEnd("finished")
    assert apps.asked_in == []
