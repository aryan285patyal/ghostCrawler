"""The windows on this PC, through Win32."""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_list only works on Windows")

import ctypes
from collections.abc import Sequence
from ctypes import wintypes

from ghostcrawler.geometry import Area
from ghostcrawler.screen import ShownWindow

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
GW_OWNER = 4
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

# A private handle, so these signatures do not affect other users of ctypes.windll.
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
dwmapi = ctypes.WinDLL("dwmapi")
dwmapi.DwmGetWindowAttribute.argtypes = [
    wintypes.HWND,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long


def shown_windows() -> Sequence[ShownWindow]:
    """From the front to the back. The process must already use physical pixels."""
    return [
        ShownWindow(title_of(window), area)
        for window in _all_windows()
        if _is_showing(window) and (area := area_of(window))
    ]


def ordinary_windows() -> Sequence[int]:
    """What a person would call windows, also minimised ones, from the front to the back."""
    return [
        window
        for window in _all_windows()
        if is_there(window)
        and not user32.GetWindow(window, GW_OWNER)  # Which a dialog has.
        and not user32.GetWindowLongW(window, GWL_EXSTYLE) & (WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT)
    ]


def _all_windows() -> Sequence[int]:
    found: list[int] = []

    def record(window: int, _: int) -> bool:
        found.append(window)
        return True

    if not user32.EnumWindows(WNDENUMPROC(record), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return found


def _is_showing(window: int) -> bool:
    if not is_there(window) or user32.IsIconic(window):
        return False
    # Clicks go straight through these. They are overlays, such as a recorder's frame.
    return not user32.GetWindowLongW(window, GWL_EXSTYLE) & WS_EX_TRANSPARENT


def is_there(window: int) -> bool:
    """Whether the user can see it or, if it is minimised, bring it back."""
    if not user32.IsWindowVisible(window):
        return False
    # Windows counts apps that wait in the background or on another virtual desktop as visible.
    cloaked = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(
        window, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
    )
    return not cloaked.value


def area_of(window: int) -> Area | None:
    """Where the window is, without the invisible border that Windows puts around it."""
    rect = wintypes.RECT()
    failed = dwmapi.DwmGetWindowAttribute(
        window, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
    )
    if failed or rect.right <= rect.left or rect.bottom <= rect.top:
        return None
    return Area(rect.left, rect.top, rect.right, rect.bottom)


def title_of(window: int) -> str:
    title = ctypes.create_unicode_buffer(user32.GetWindowTextLengthW(window) + 1)
    user32.GetWindowTextW(window, title, len(title))
    # A title can hold half a character, which is not valid text.
    return title.value.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
