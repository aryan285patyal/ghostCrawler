"""Moves the real pointer. Run on Windows with: uv run pytest -m real_pointer"""

import subprocess
import sys
from collections.abc import Iterator

import pytest

from ghostcrawler import MouseBackend, MoveAction, Point, perform
from ghostcrawler.backend import real_mouse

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
        # A diagonal of odd steps, plus the far corner, where rounding errors show up.
        width, height = monitor.right - monitor.left, monitor.bottom - monitor.top
        targets = [
            Point(monitor.left + offset % width, monitor.top + offset % height)
            for offset in range(0, max(width, height), 37)
        ]
        targets.append(Point(monitor.right - 1, monitor.bottom - 1))
        for target in targets:
            result = perform(MoveAction(x=target.x, y=target.y))
            assert result.ok, result.error
            assert result.end == target


def test_commands_move_and_report_the_real_pointer(mouse: MouseBackend) -> None:
    def ghostcrawler(*args: str) -> str:
        command = [sys.executable, "-m", "ghostcrawler", "mouse", *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout

    ghostcrawler("move", "123", "77")

    assert ghostcrawler("position").strip() == "123 77"
