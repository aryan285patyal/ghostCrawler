import os
import subprocess
import sys
import time
from collections.abc import Callable

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from ghostcrawler.gui.countdown import Countdown


@pytest.fixture
def countdown() -> Countdown:
    return Countdown()


@pytest.fixture
def ends(countdown: Countdown) -> list[tuple[Exception | None, bool]]:
    """How it ended each time, and whether it still showed then."""
    ends: list[tuple[Exception | None, bool]] = []
    countdown.ended.connect(lambda why: ends.append((why, countdown.isVisible())))
    return ends


def go_on() -> None:
    """A check that never asks it to end."""


def wait_for(happened: Callable[[], object]) -> None:
    deadline = time.perf_counter() + 5
    while not happened():
        assert time.perf_counter() < deadline, "It never happened"
        QTest.qWait(1)


def text_of(countdown: Countdown) -> str:
    return " ".join(label.text() for label in countdown.findChildren(QLabel))


def test_it_shows_the_seconds_left_and_is_gone_when_they_are_up(
    countdown: Countdown, ends: list[tuple[Exception | None, bool]]
) -> None:
    began = time.perf_counter()

    countdown.start(1.2, go_on)
    assert countdown.isVisible() and "2" in text_of(countdown) and "Esc" in text_of(countdown)
    wait_for(lambda: "1" in text_of(countdown))
    assert ends == []
    wait_for(lambda: ends)

    assert time.perf_counter() - began >= 1.2
    assert ends == [(None, False)]


def test_it_ends_early_with_what_the_check_raises(
    countdown: Countdown, ends: list[tuple[Exception | None, bool]]
) -> None:
    refusals: list[Exception] = []

    def check() -> None:
        if refusals:
            raise refusals[0]

    countdown.start(60, check)
    QTest.qWait(30)
    assert ends == []
    refusals.append(OSError("no"))
    wait_for(lambda: ends)

    assert ends == [(refusals[0], False)]


def test_the_check_is_made_even_without_any_time(
    countdown: Countdown, ends: list[tuple[Exception | None, bool]]
) -> None:
    problem = OSError("no")

    def check() -> None:
        raise problem

    countdown.start(0, check)
    assert ends == []  # Never before start returns.
    wait_for(lambda: ends)

    assert ends == [(problem, False)]


def test_it_can_be_used_again(
    countdown: Countdown, ends: list[tuple[Exception | None, bool]]
) -> None:
    for times in (1, 2):
        countdown.start(0.01, go_on)
        wait_for(lambda: len(ends) == times)
    QTest.qWait(50)

    assert ends == [(None, False)] * 2


def test_it_asks_not_to_take_the_focus(countdown: Countdown) -> None:
    """Qt without a display gives every window the focus, so this cannot see whether it does."""
    assert countdown.isWindow()
    assert countdown.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has these styles")
def test_windows_will_not_give_it_the_focus() -> None:
    # In a program of its own, with Qt's real windows. It is made but never shown.
    code = """
import ctypes
from PySide6.QtWidgets import QApplication
from ghostcrawler.gui.countdown import Countdown
app = QApplication([])
countdown = Countdown()
GWL_EXSTYLE, WS_EX_NOACTIVATE = -20, 0x08000000
style = ctypes.windll.user32.GetWindowLongW(ctypes.c_void_p(countdown.winId()), GWL_EXSTYLE)
assert app.platformName() == "windows" and not countdown.isVisible()
assert style & WS_EX_NOACTIVATE, hex(style)
"""
    done = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "QT_QPA_PLATFORM": "windows"},
        capture_output=True,
        text=True,
    )
    assert (done.returncode, done.stderr) == (0, "")
