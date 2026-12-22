"""Checks what would be sent to Windows, without sending it."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("needs Windows", allow_module_level=True)

from typing import Any

from ghostcrawler import windows
from ghostcrawler.settings import Button

LEFT = [windows.MOUSEEVENTF_LEFTDOWN, windows.MOUSEEVENTF_LEFTUP]
RIGHT = [windows.MOUSEEVENTF_RIGHTDOWN, windows.MOUSEEVENTF_RIGHTUP]


# SendInput acts on the physical buttons, so swapping them in Windows swaps what it presses.
@pytest.mark.parametrize(
    ("button", "swapped", "sent"),
    [("left", 0, LEFT), ("right", 0, RIGHT), ("left", 1, RIGHT), ("right", 1, LEFT)],
)
def test_left_means_the_main_button_even_when_swapped(
    monkeypatch: pytest.MonkeyPatch, button: Button, swapped: int, sent: list[int]
) -> None:
    flags: list[int] = []

    class FakeUser32:
        def GetSystemMetrics(self, index: int) -> int:
            assert index == windows.SM_SWAPBUTTON
            return swapped

        def SendInput(self, count: int, event: Any, size: int) -> int:
            flags.append(event._obj.mi.dwFlags)
            return count

    mouse = windows.WindowsMouseBackend()
    monkeypatch.setattr(windows, "user32", FakeUser32())

    mouse.press(button)
    mouse.release(button)

    assert flags == sent
