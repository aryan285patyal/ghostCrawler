"""Moves the real pointer. Run on Windows with: uv run pytest -m real_pointer"""

import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, TypeVar

import pytest

from ghostcrawler import (
    Action,
    ClickAction,
    HoldAction,
    MouseBackend,
    MouseSettings,
    MouseStopped,
    MoveAction,
    Point,
    perform,
    perform_all,
    release,
)
from ghostcrawler.backend import real_mouse
from ghostcrawler.keyboard import real_keyboard
from ghostcrawler.settings import Button

if TYPE_CHECKING:
    import tkinter

T = TypeVar("T")

pytestmark = [
    pytest.mark.real_pointer,
    pytest.mark.skipif(sys.platform != "win32", reason="needs a real Windows mouse"),
]


@pytest.fixture
def mouse() -> Iterator[MouseBackend]:
    mouse = real_mouse()
    before = mouse.position()
    yield mouse
    mouse.move_to(before)


def test_move_lands_exactly_on_every_monitor(mouse: MouseBackend) -> None:
    monitors = mouse.monitors()
    assert monitors
    for monitor in monitors:
        # A diagonal of odd steps, then the edges and corners. Windows can ignore
        # simulated input to the left edge, and rounding errors show at the far ones.
        width, height = monitor.width, monitor.height
        targets = [
            Point(monitor.left + offset % width, monitor.top + offset % height)
            for offset in range(0, max(width, height), 37)
        ]
        targets += [
            Point(x, y)
            for x in (monitor.left, monitor.left + 1, monitor.left + width // 2, monitor.right - 1)
            for y in (monitor.top, monitor.top + 1, monitor.top + height // 2, monitor.bottom - 1)
        ]
        results = [perform(MoveAction(x=point.x, y=point.y, duration_s=0)) for point in targets]
        assert [result.error for result in results if not result.ok] == []
        assert [result.end for result in results] == targets


def test_commands_move_and_report_the_real_pointer(mouse: MouseBackend) -> None:
    def ghostcrawler(*args: str) -> str:
        command = [sys.executable, "-m", "ghostcrawler", "mouse", *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout

    ghostcrawler("move", "123", "77", "--duration", "0")

    assert ghostcrawler("position").strip() == "123 77"


@pytest.mark.parametrize("duration_s", [0.2, 1, 3])
def test_timed_move_takes_the_requested_time(mouse: MouseBackend, duration_s: float) -> None:
    perform(MoveAction(x=100, y=100, duration_s=0))
    began = time.perf_counter()

    result = perform(MoveAction(x=800, y=400, duration_s=duration_s))

    assert result.ok, result.error
    assert time.perf_counter() - began == pytest.approx(duration_s, rel=0.05)


@pytest.mark.parametrize("figure", ["circle", "triangle"])
def test_a_figure_does_not_change_the_time_or_the_landing(
    mouse: MouseBackend, figure: str
) -> None:
    perform(MoveAction(x=100, y=100, duration_s=0))
    began = time.perf_counter()

    result = perform(MoveAction(x=700, y=400, duration_s=1, figure=figure))

    assert result.ok, result.error
    assert time.perf_counter() - began == pytest.approx(1, rel=0.05)
    assert mouse.position() == Point(700, 400)


TITLE = "GhostCrawler mouse test"


class Window:
    """A small window of the test's own, so that nothing else can be pressed."""

    def __init__(self, tk: "tkinter.Toplevel") -> None:
        self._tk = tk
        self.events: list[tuple[str, int]] = []
        self.times: list[float] = []
        self.places: list[Point] = []
        tk.title(TITLE)
        tk.geometry("300x200+200+200")
        tk.attributes("-topmost", True)
        tk.bind("<ButtonPress>", self._record)
        tk.bind("<ButtonRelease>", self._record)
        tk.update()
        self.left = Point(tk.winfo_rootx() + 50, tk.winfo_rooty() + 100)
        self.right = Point(tk.winfo_rootx() + 250, tk.winfo_rooty() + 100)
        for point in (self.left, self.right):
            if tk.winfo_containing(point.x, point.y) is None:
                pytest.skip("another window is in front of the test window")

    def point_at_left(self) -> None:
        """Make sure that whatever is pressed next is pressed in this window."""
        result = perform(MoveAction(x=self.left.x, y=self.left.y, duration_s=0))
        assert result.ok, result.error

    def take_the_keys(self) -> None:
        """Bring this window to the front, so that Esc is not pressed in any other program."""
        click = ClickAction(x=self.left.x, y=self.left.y, duration_s=0)
        assert self.watch(lambda: perform(click)).ok
        front = real_keyboard().front_window()
        if front is None or front.title != TITLE:
            pytest.skip("another window is in front of the test window")
        self.events.clear()

    def _record(self, event: "tkinter.Event[tkinter.Misc]") -> None:
        self.events.append((str(event.type.name), int(event.num)))
        self.times.append(time.perf_counter())
        self.places.append(Point(event.x_root, event.y_root))

    def watch(self, act: Callable[[], T]) -> T:
        """Do something in the background while noting when each press arrives here."""
        with ThreadPoolExecutor() as background:
            acting = background.submit(act)
            settled = 0
            while settled < 100:  # A little longer, for the last events to arrive.
                self._tk.update()
                time.sleep(0.001)
                settled += acting.done()
            return acting.result()


@pytest.fixture(scope="module")
def toolkit() -> Iterator["tkinter.Tk"]:
    """Shared, because starting one for each of these tests occasionally failed."""
    import tkinter  # Not every Python on Linux has it, and this only runs on Windows.

    tk = tkinter.Tk()
    tk.withdraw()
    yield tk
    tk.destroy()


@pytest.fixture
def window(mouse: MouseBackend, toolkit: "tkinter.Tk") -> Iterator[Window]:
    import tkinter

    tk = tkinter.Toplevel(toolkit)
    try:
        yield Window(tk)
    finally:
        tk.destroy()
        toolkit.update()


BUTTONS = pytest.mark.parametrize(("button", "number"), [("left", 1), ("right", 3)])


@BUTTONS
def test_click_presses_and_releases_the_real_button(
    window: Window, button: Button, number: int
) -> None:
    to = window.left
    click = ClickAction(x=to.x, y=to.y, button=button, click_hold_s=0.2, duration_s=0.2)

    result = window.watch(lambda: perform(click))

    assert result.ok, result.error
    assert window.events == [("ButtonPress", number), ("ButtonRelease", number)]
    assert window.times[1] - window.times[0] == pytest.approx(0.2, abs=0.04)


@BUTTONS
def test_hold_lasts_the_requested_time(window: Window, button: Button, number: int) -> None:
    window.point_at_left()

    result = window.watch(lambda: perform(HoldAction(button=button, hold_s=2)))

    assert result.ok, result.error
    assert window.events == [("ButtonPress", number), ("ButtonRelease", number)]
    assert window.times[1] - window.times[0] == pytest.approx(2, rel=0.05)


@BUTTONS
def test_move_with_a_hold_presses_at_the_start_and_releases_on_the_target(
    window: Window, button: Button, number: int
) -> None:
    window.point_at_left()
    move = MoveAction(x=window.right.x, y=window.right.y, duration_s=0.3, hold=button)

    result = window.watch(lambda: perform(move))

    assert result.ok, result.error
    assert window.events == [("ButtonPress", number), ("ButtonRelease", number)]
    assert window.places == [window.left, window.right]


@pytest.mark.parametrize("ending", ["ctrl_c", "ctrl_break", "forgotten"])
def test_a_program_that_ends_during_a_hold_releases_the_button(
    window: Window, ending: str
) -> None:
    window.point_at_left()
    code = {
        "ctrl_c": "import signal, threading; from ghostcrawler import *;"
        "threading.Timer(0.5, signal.raise_signal, [signal.SIGINT]).start();"
        "perform(HoldAction(hold_s=20))",
        "ctrl_break": "from ghostcrawler import *; perform(HoldAction(hold_s=20))",
        "forgotten": "from ghostcrawler import *; import time; press('left'); time.sleep(0.3)",
    }[ending]

    def run() -> None:
        # Its own group, so that Ctrl+Break does not reach the tests too.
        group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP")
        program = subprocess.Popen(
            [sys.executable, "-c", code], creationflags=group, stderr=subprocess.DEVNULL
        )
        try:
            if ending == "ctrl_break":
                deadline = time.perf_counter() + 10
                while not window.events and time.perf_counter() < deadline:
                    time.sleep(0.01)
                program.send_signal(getattr(signal, "CTRL_BREAK_EVENT"))
            program.wait(10)
        finally:
            program.kill()

    try:
        window.watch(run)
    finally:
        if len(window.events) != 2:
            release("left")  # Do not leave the button stuck because of a failing test.

    assert window.events == [("ButtonPress", 1), ("ButtonRelease", 1)]


@pytest.mark.parametrize("wait_s", [0.2, 1])
def test_waits_take_the_requested_time(mouse: MouseBackend, wait_s: float) -> None:
    at = mouse.position()
    action = MoveAction(x=at.x, y=at.y, duration_s=0, wait_before_s=wait_s, wait_after_s=wait_s)
    began = time.perf_counter()

    result = perform(action)

    assert result.ok, result.error
    assert time.perf_counter() - began == pytest.approx(2 * wait_s, rel=0.05)
    assert result.waited_s == pytest.approx(2 * wait_s, rel=0.05)


def press_escape() -> None:
    import ctypes

    for flags in (0, 2):  # Down, then up again after 30 ms, which is a very quick tap.
        getattr(ctypes, "windll").user32.keybd_event(0x1B, 0, flags, 0)
        time.sleep(0.03)


def push_the_mouse() -> None:
    """Moves relative to where the pointer is, as a real mouse does, about 1000 px a second."""
    import ctypes

    for _ in range(30):
        getattr(ctypes, "windll").user32.mouse_event(1, 5, 5, 0, 0)
        time.sleep(0.007)


@pytest.mark.parametrize(
    ("act", "reason", "within_s"),
    [(press_escape, "Esc", 0.1), (push_the_mouse, "by hand", 0.3)],
)
@pytest.mark.parametrize("kind", ["move", "figure", "hold", "wait"])
def test_the_user_can_take_the_mouse_back(
    window: Window, act: Callable[[], None], reason: str, within_s: float, kind: str
) -> None:
    window.take_the_keys()
    x, y = window.right.x, window.right.y
    actions: dict[str, Action] = {
        "move": MoveAction(x=x, y=y, duration_s=5, hold="left"),
        "figure": MoveAction(x=x, y=y, duration_s=5, figure="circle", figure_at=0),
        "hold": HoldAction(hold_s=5),
        "wait": MoveAction(x=x, y=y, duration_s=0, wait_after_s=5),
    }
    acted: list[float] = []

    def act_soon() -> None:
        time.sleep(0.7)
        acted.append(time.perf_counter())
        act()

    def run() -> float:
        with ThreadPoolExecutor() as user:
            user.submit(act_soon)
            with pytest.raises(MouseStopped, match=reason):
                perform(actions[kind])
            return time.perf_counter()

    stopped = window.watch(run)

    assert 0 < stopped - acted[0] < within_s
    if kind in ("move", "hold"):
        assert window.events == [("ButtonPress", 1), ("ButtonRelease", 1)]


def test_esc_is_noticed_even_while_nothing_is_looking(
    mouse: MouseBackend, window: Window
) -> None:
    window.take_the_keys()
    at = mouse.position()
    results = perform_all([MoveAction(x=at.x, y=at.y, duration_s=0)] * 2, mouse)

    assert next(results).ok
    press_escape()
    time.sleep(0.2)

    with pytest.raises(MouseStopped, match="Esc"):
        next(results)
    assert perform(MoveAction(x=at.x, y=at.y, duration_s=0), mouse).ok  # Only once.


def test_its_own_movement_never_stops_it(mouse: MouseBackend) -> None:
    settings = MouseSettings(duration_s=0.05, jitter_std_px=60, jitter_spacing_px=5)
    actions = [MoveAction(x=100 + i % 2 * 600, y=100 + i * 5, seed=i) for i in range(100)]

    results = list(perform_all(actions, mouse, settings))

    assert [result.error for result in results] == [None] * 100
