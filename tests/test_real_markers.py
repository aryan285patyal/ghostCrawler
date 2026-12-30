"""Check the actual Calibration window on a Windows desktop."""

import ctypes
import os
import sys
import time
from ctypes import wintypes

import pytest

from ghostcrawler.markers import marker_image, show_markers
from ghostcrawler.screen import ScreenError, capture, real_screen

pytestmark = [
    pytest.mark.real_screen,
    pytest.mark.skipif(sys.platform != "win32", reason="needs a Windows desktop"),
]


def test_the_marker_window_fills_the_monitor_and_closes_on_escape() -> None:
    for monitor in range(1, len(real_screen().monitors()) + 1):
        check_monitor(monitor)


def check_monitor(monitor: int) -> None:
    user = ctypes.WinDLL("user32")
    user.WindowFromPoint.argtypes = [wintypes.POINT]
    user.WindowFromPoint.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    with show_markers(monitor) as screen:
        expected = marker_image(screen.layout)
        time.sleep(0.3)
        shot = capture(monitor)
        assert shot.area == screen.layout.area
        assert shot.image.tobytes() == expected.tobytes()
        centre = screen.layout.grid[4].centre
        window = user.WindowFromPoint(wintypes.POINT(centre.x, centre.y))
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(window, ctypes.byref(owner))
        assert owner.value == os.getpid()
        # Send Esc only to the test window, never to another program.
        assert user.PostMessageW(window, 0x0100, 0x1B, 0x00010001)
        assert user.PostMessageW(window, 0x0101, 0x1B, 0xC0010001)
        assert screen.closed.wait(2)


def test_the_marker_window_closes_on_failure() -> None:
    with pytest.raises(RuntimeError, match="model failed"):
        with show_markers() as screen:
            raise RuntimeError("model failed")
    assert screen.closed.is_set()


def test_a_window_that_cannot_cover_the_monitor_closes_on_startup_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import tkinter

    monkeypatch.setattr(tkinter.Tk, "winfo_width", lambda _: 1)
    with pytest.raises(ScreenError, match="did not cover"):
        with show_markers():
            pytest.fail("A window with the wrong dimensions was accepted")
