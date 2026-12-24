"""Qt crashes or hangs at random if a QObject is destroyed outside the main thread, which Python's
garbage collector does if it runs in another one."""

import gc
import threading
import time
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QObject, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QListWidget, QPushButton, QSpinBox

from ghostcrawler import (
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeScreen,
    HoldAction,
    MouseSettings,
    Point,
)
from ghostcrawler.backend import StopCheck, pause
from ghostcrawler.cli import main
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.window import MainWindow
from ghostcrawler.preview import Line, sample_paths
from ghostcrawler.settings import Button


class Cyclic(QObject):
    """Only the garbage collector can destroy it, as with many widgets that have a lambda."""

    destroyed_in: list[threading.Thread] = []

    def __init__(self) -> None:
        super().__init__()
        self.itself = self

    def __del__(self) -> None:
        self.destroyed_in.append(threading.current_thread())


@pytest.fixture
def as_in_a_new_program() -> Iterator[None]:
    """With Python's own garbage collection, which the other tests here do without."""
    Cyclic.destroyed_in.clear()
    gc.enable()
    yield
    gc.disable()


def test_the_gui_destroys_its_garbage_in_the_main_thread_only(
    as_in_a_new_program: None,
    mouse: FakeMouseBackend,
    keyboard: FakeKeyboardBackend,
    screen: FakeScreen,
) -> None:
    """While the picture of the Settings View is drawn in another thread, which allocates a lot."""
    destroyed_meanwhile: list[int] = []

    def use() -> None:
        [window] = [w for w in QApplication.topLevelWidgets() if isinstance(w, MainWindow)]
        try:
            [sidebar] = window.findChildren(QListWidget, "sidebar")
            sidebar.setCurrentRow(1)
            [curve] = [
                each
                for each in window.findChildren(QLineEdit)
                if each.accessibleName() == "mouse.curve_std"
            ]
            before = curve.text()
            for number in range(40):
                for _ in range(20):
                    Cyclic()
                curve.setText(f"0.{number + 10}")
                QTest.qWait(25)
            curve.setText(before)
            destroyed_meanwhile.append(len(Cyclic.destroyed_in))
        finally:
            window.close()

    QTimer.singleShot(0, use)

    assert main(["gui"], mouse, screen, keyboard) == 0
    assert destroyed_meanwhile[0] > 400, "Garbage piles up while the GUI is open"
    assert set(Cyclic.destroyed_in) == {threading.main_thread()}
    assert len(Cyclic.destroyed_in) == 800, "Some is left for any thread to destroy later"
    assert gc.isenabled()


def test_the_tests_of_the_gui_are_protected_as_well() -> None:
    Cyclic.destroyed_in.clear()

    def allocate() -> None:
        for _ in range(100):
            _ = [[] for _ in range(10_000)]

    for _ in range(1000):
        Cyclic()
    worker = threading.Thread(target=allocate)
    worker.start()
    worker.join()
    assert Cyclic.destroyed_in == []

    QTest.qWait(300)
    assert Cyclic.destroyed_in == [threading.main_thread()] * 1000


def test_no_thread_goes_on_once_the_gui_has_ended(
    keyboard: FakeKeyboardBackend, screen: FakeScreen, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Such as when Windows ends it, which asks no window to close first. A thread could then
    have the last reference to a QObject."""
    pressed = threading.Event()
    going_on = {"drawing", "run"}

    class SlowMouse(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            pressed.set()
            try:
                pause(seconds, check)
            finally:
                time.sleep(0.2)

        def release(self, button: Button) -> None:
            super().release(button)
            going_on.discard("run")

    def draw_slowly(start: Point, target: Point, settings: MouseSettings, seed: int) -> list[Line]:
        time.sleep(0.5)
        going_on.discard("drawing")
        return sample_paths(start, target, settings, seed)

    monkeypatch.setattr("ghostcrawler.gui.settings_view.sample_paths", draw_slowly)

    def use() -> None:
        [window] = [w for w in QApplication.topLevelWidgets() if isinstance(w, MainWindow)]
        try:
            [actions] = window.findChildren(ActionsView)
            actions._actions.load([HoldAction(hold_s=60)])
            [countdown] = [
                each
                for each in actions.findChildren(QSpinBox)
                if each.accessibleName() == "Countdown"
            ]
            countdown.setValue(0)
            [run] = [b for b in actions.findChildren(QPushButton) if b.text() == "Run all"]
            run.click()
            QTest.qWait(100)
            assert pressed.is_set()
            [sidebar] = window.findChildren(QListWidget, "sidebar")
            sidebar.setCurrentRow(1)
            window.showNormal()
            QTest.qWait(50)
        finally:
            QApplication.exit(0)  # Unlike quit(), it does not close the windows first.

    QTimer.singleShot(0, use)

    mouse = SlowMouse()
    main(["gui"], mouse, screen, keyboard)
    still_going_on = set(going_on)
    QApplication.processEvents()  # The end of the run is still to be told, which needs the window.

    assert still_going_on == set()
    assert mouse.calls == [("press", "left"), ("release", "left")]
