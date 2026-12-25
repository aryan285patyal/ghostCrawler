"""Changing the size of one window, through Win32."""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_sizing only works on Windows")

import ctypes
from ctypes import wintypes

from ghostcrawler.geometry import Area
from ghostcrawler.windows_list import area_of

GWL_STYLE = -16
WS_MAXIMIZEBOX = 0x00010000
WS_THICKFRAME = 0x00040000
SW_MAXIMIZE = 3
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_ASYNCWINDOWPOS = 0x4000
MONITOR_DEFAULTTONEAREST = 2


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


# A private handle, so these signatures do not affect other users of ctypes.windll.
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.IsZoomed.restype = wintypes.BOOL
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindowAsync.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = wintypes.BOOL


def is_maximised(window: int) -> bool:
    return bool(user32.IsZoomed(window))


def maximise(window: int) -> None:
    # Windows would do it even if the window has no button for it, and is not made for that.
    if user32.GetWindowLongW(window, GWL_STYLE) & WS_MAXIMIZEBOX:
        user32.ShowWindowAsync(window, SW_MAXIMIZE)


def room_around(window: int) -> Area:
    """The part of the window's monitor that the taskbar leaves free."""
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    monitor = user32.MonitorFromWindow(window, MONITOR_DEFAULTTONEAREST)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        raise OSError("Windows does not say how large the monitor is")
    room = info.rcWork
    return Area(room.left, room.top, room.right, room.bottom)


def place(window: int, area: Area) -> None:
    """The area is where the window is seen. The process must already use physical pixels."""
    # The same as above, for a window whose edges cannot be dragged.
    if not user32.GetWindowLongW(window, GWL_STYLE) & WS_THICKFRAME:
        return
    whole = wintypes.RECT()
    if not user32.GetWindowRect(window, ctypes.byref(whole)):
        raise ctypes.WinError(ctypes.get_last_error())
    # Windows counts the invisible border too. It is not the same for every window.
    seen = area_of(window) or Area(whole.left, whole.top, whole.right, whole.bottom)
    left, top = area.left + whole.left - seen.left, area.top + whole.top - seen.top
    width = area.width + whole.right - whole.left - seen.width
    height = area.height + whole.bottom - whole.top - seen.height
    # ASYNC, because it would otherwise wait for a window that hangs.
    flags = SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS
    if not user32.SetWindowPos(window, None, left, top, width, height, flags):
        raise ctypes.WinError(ctypes.get_last_error())
