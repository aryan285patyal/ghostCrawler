"""What Windows is asked for to size a window. A stand-in answers, so no window changes."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("needs Windows", allow_module_level=True)

import ctypes
from ctypes import wintypes

from ghostcrawler import windows_sizing
from ghostcrawler.geometry import Area


class OneWindow:
    """Stands in for user32, with a window that has an invisible border."""

    def __init__(self, style: int) -> None:
        self._style = style
        self.asked: list[tuple[int, ...]] = []

    def GetWindowLongW(self, window: int, index: int) -> int:
        return self._style

    def GetWindowRect(self, window: int, rect: "ctypes._Pointer[wintypes.RECT]") -> int:
        found = ctypes.cast(rect, ctypes.POINTER(wintypes.RECT)).contents
        found.left, found.top, found.right, found.bottom = 88, 100, 512, 412
        return 1

    def SetWindowPos(self, window: int, after: None, *place: int) -> int:
        self.asked.append(place[:4])
        return 1

    def ShowWindowAsync(self, window: int, how: int) -> int:
        self.asked.append((how,))
        return 1


def stand_in(monkeypatch: pytest.MonkeyPatch, style: int) -> OneWindow:
    windows = OneWindow(style)
    monkeypatch.setattr(windows_sizing, "user32", windows)
    monkeypatch.setattr(windows_sizing, "area_of", lambda window: Area(100, 100, 500, 400))
    return windows


def test_the_invisible_border_is_added_around_the_place(monkeypatch: pytest.MonkeyPatch) -> None:
    windows = stand_in(monkeypatch, windows_sizing.WS_THICKFRAME)

    windows_sizing.place(1, Area(50, 60, 1330, 860))

    assert windows.asked == [(38, 60, 1304, 812)]


def test_a_window_is_maximised(monkeypatch: pytest.MonkeyPatch) -> None:
    windows = stand_in(monkeypatch, windows_sizing.WS_MAXIMIZEBOX)

    windows_sizing.maximise(1)

    assert windows.asked == [(3,)]  # SW_MAXIMIZE


def test_a_window_that_the_user_could_not_size_is_left_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows = stand_in(monkeypatch, 0)

    windows_sizing.maximise(1)
    windows_sizing.place(1, Area(50, 60, 1330, 860))

    assert windows.asked == []
