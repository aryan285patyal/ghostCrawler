"""The real mouse, driven through Win32."""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows only works on Windows")

import ctypes
import time
from collections.abc import Sequence
from ctypes import wintypes

from ghostcrawler.geometry import Area, Point, to_absolute
from ghostcrawler.settings import Button

INPUT_MOUSE = 0
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000

SM_SWAPBUTTON = 23
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
DPI_AWARENESS_PER_MONITOR_AWARE = 2


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class INPUT(ctypes.Structure):
    # Win32 has a union here. MOUSEINPUT is its largest member, so the size is right.
    _fields_ = [("type", wintypes.DWORD), ("mi", MOUSEINPUT)]


MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL,
    wintypes.HMONITOR,
    wintypes.HDC,
    ctypes.POINTER(wintypes.RECT),
    wintypes.LPARAM,
)

# A private handle, so these signatures do not affect other users of ctypes.windll.
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SetProcessDpiAwarenessContext.argtypes = [wintypes.HANDLE]
user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
user32.GetThreadDpiAwarenessContext.argtypes = []
user32.GetThreadDpiAwarenessContext.restype = wintypes.HANDLE
user32.GetAwarenessFromDpiAwarenessContext.argtypes = [wintypes.HANDLE]
user32.GetAwarenessFromDpiAwarenessContext.restype = ctypes.c_int
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.EnumDisplayMonitors.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(wintypes.RECT),
    MONITORENUMPROC,
    wintypes.LPARAM,
]
user32.EnumDisplayMonitors.restype = wintypes.BOOL
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT


class WindowsMouseBackend:
    def __init__(self) -> None:
        _use_physical_pixels()

    def monitors(self) -> Sequence[Area]:
        found: list[Area] = []

        def record(_monitor: int, _hdc: int, rect: "ctypes._Pointer[wintypes.RECT]", _: int) -> bool:
            area = rect.contents
            found.append(Area(area.left, area.top, area.right, area.bottom))
            return True

        if not user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(record), 0):
            raise OSError("Windows could not list the monitors")
        return found

    def position(self) -> Point:
        point = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(point)):
            raise ctypes.WinError(ctypes.get_last_error())
        return Point(point.x, point.y)

    def move_to(self, target: Point) -> None:
        dx, dy = to_absolute(target, _virtual_desktop())
        _send(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, dx, dy)
        # Some versions of Windows 11 accept input aimed at the left edge of the desktop
        # and then ignore it. SetCursorPos still reaches it. `perform` checks the landing.
        if self.position() != target:
            user32.SetCursorPos(target.x, target.y)

    def press(self, button: Button) -> None:
        _send(MOUSEEVENTF_LEFTDOWN if _is_physical_left(button) else MOUSEEVENTF_RIGHTDOWN)

    def release(self, button: Button) -> None:
        _send(MOUSEEVENTF_LEFTUP if _is_physical_left(button) else MOUSEEVENTF_RIGHTUP)

    def wait(self, seconds: float) -> None:
        time.sleep(seconds)


def _send(flags: int, dx: int = 0, dy: int = 0) -> None:
    event = INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dx=dx, dy=dy, dwFlags=flags))
    if user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT)) != 1:
        code = ctypes.get_last_error()
        raise OSError(f"Windows did not accept the mouse input (error code {code})")


def _is_physical_left(button: Button) -> bool:
    """Windows swaps injected buttons too when the user has swapped them, so undo that."""
    swapped: bool = user32.GetSystemMetrics(SM_SWAPBUTTON) != 0
    return (button == "left") != swapped


def _use_physical_pixels() -> None:
    """Stop Windows scaling coordinates by each monitor's display scaling."""
    if user32.SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2):
        return
    # It can only be set once per process, so failing is fine if it is already right.
    current = user32.GetAwarenessFromDpiAwarenessContext(user32.GetThreadDpiAwarenessContext())
    if current != DPI_AWARENESS_PER_MONITOR_AWARE:
        raise OSError(
            "This process is not per-monitor DPI-aware, so coordinates would be wrong. "
            "Another library may have set its DPI awareness first"
        )


def _virtual_desktop() -> Area:
    left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    return Area(
        left,
        top,
        left + user32.GetSystemMetrics(SM_CXVIRTUALSCREEN),
        top + user32.GetSystemMetrics(SM_CYVIRTUALSCREEN),
    )
