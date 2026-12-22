"""Moves the real pointer. Run on Windows with: uv run pytest -m real_pointer"""

import subprocess
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest

from ghostcrawler import ClickAction, MouseBackend, MoveAction, Point, perform
from ghostcrawler.backend import real_mouse
from ghostcrawler.settings import Button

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


@pytest.mark.parametrize(("button", "number"), [("left", 1), ("right", 3)])
def test_click_presses_and_releases_the_real_button(
    mouse: MouseBackend, button: Button, number: int
) -> None:
    import tkinter  # Not every Python on Linux has it, and this only runs on Windows.

    # Clicks only inside a window of its own, so that nothing else can be pressed.
    window = tkinter.Tk()
    try:
        window.geometry("300x200+200+200")
        window.attributes("-topmost", True)
        events: list[tuple[str, int]] = []
        times: list[float] = []

        def record(event: "tkinter.Event[tkinter.Misc]") -> None:
            events.append((str(event.type.name), int(event.num)))
            times.append(time.perf_counter())

        window.bind("<ButtonPress>", record)
        window.bind("<ButtonRelease>", record)
        window.update()
        target = Point(window.winfo_rootx() + 150, window.winfo_rooty() + 100)
        if window.winfo_containing(target.x, target.y) is None:
            pytest.skip("another window is in front of the test window")

        click = ClickAction(
            x=target.x, y=target.y, button=button, click_hold_s=0.2, duration_s=0.2
        )
        # In the background, so that the window can note when each event arrives.
        with ThreadPoolExecutor() as background:
            clicking = background.submit(perform, click)
            deadline = time.perf_counter() + 2
            while len(events) < 2 and time.perf_counter() < deadline:
                window.update()
                time.sleep(0.001)
            result = clicking.result()
    finally:
        window.destroy()

    assert result.ok, result.error
    assert events == [("ButtonPress", number), ("ButtonRelease", number)]
    assert times[1] - times[0] == pytest.approx(0.2, abs=0.04)
