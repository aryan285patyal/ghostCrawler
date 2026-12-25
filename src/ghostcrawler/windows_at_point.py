"""What a press of a mouse button would go to, through Win32."""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_at_point only works on Windows")

import ctypes
from collections.abc import Sequence
from ctypes import wintypes

from ghostcrawler.apps import AppWindow, AtPoint
from ghostcrawler.geometry import Area, Point
from ghostcrawler.windows_list import GWL_EXSTYLE, WS_EX_TRANSPARENT, area_of, is_there, title_of
from ghostcrawler.windows_of_apps import GA_ROOTOWNER, front_window

GA_ROOT = 2
GW_HWNDPREV = 3
WS_EX_LAYERED = 0x00080000
LETS_CLICKS_THROUGH = WS_EX_LAYERED | WS_EX_TRANSPARENT
LONGEST_CLASS = 257
MENU = "#32768"
PARTS_OF_WINDOWS = {
    "Shell_TrayWnd": "the taskbar",
    "Shell_SecondaryTrayWnd": "the taskbar",
    "Progman": "the desktop",
    "WorkerW": "the desktop",
}
"""By class, because they have no title, or one that nobody knows."""


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


# A private handle, so these signatures do not affect other users of ctypes.windll.
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.GetGUIThreadInfo.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsWindowEnabled.argtypes = [wintypes.HWND]
user32.IsWindowEnabled.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL


def at_point(point: Point) -> AtPoint | None:
    """None if Windows will not say. The process must already use physical pixels."""
    # Windows itself passes over what lets clicks through, as it does for a press.
    found = user32.WindowFromPoint(wintypes.POINT(point.x, point.y))
    top = user32.GetAncestor(found, GA_ROOT) if found else None
    if not top:
        return None
    above = _disabled_above(top, point)
    if above is None:
        return None
    return covered(_described(top, point), [_described(each, point) for each in above])


def covered(there: AtPoint, disabled: Sequence[AtPoint]) -> AtPoint:
    """What is at a point that has disabled windows above what Windows says is there.

    Only the area of those is known, and a part of it can let presses through. So if they are not
    all of the same window, there is no saying which one a press would go to.
    """
    for each in disabled:
        if not each.window or not there.window or each.window.id != there.window.id:
            return AtPoint(f"{each.name}, which cannot be used now, in front of {there.name}")
    return there


def _described(top: int, point: Point) -> AtPoint:
    kind = _class(top)
    name = name_of(kind, title_of(top))
    if kind in PARTS_OF_WINDOWS:
        return AtPoint(name)
    area = area_of(top)
    if area and point not in area:
        # A press here would resize this window, but the user sees whatever is behind it.
        return AtPoint(f"the invisible edge of {name}")
    owner = user32.GetAncestor(top, GA_ROOTOWNER)
    if kind == MENU and owner in (None, top):
        owner = _owner_of_menu(top)
    return AtPoint(name, AppWindow(owner, title_of(owner)) if owner else None)


def name_of(kind: str, title: str) -> str:
    """How to show a window of this class and with this title to the user."""
    if kind == MENU:
        return "a menu"
    if kind in PARTS_OF_WINDOWS:
        return PARTS_OF_WINDOWS[kind]
    return f'the window "{title}"' if title else "a window without a title"


def _disabled_above(window: int, point: Point) -> Sequence[int] | None:
    """The disabled windows at the point that are above this one. None if Windows will not say.

    Windows says that WindowFromPoint leaves these out, but they still take the press.
    """
    found: list[int] = []
    passed = {window}
    while True:
        ctypes.set_last_error(0)
        above = user32.GetWindow(window, GW_HWNDPREV)
        if not above:
            # It is the top one, unless it has just closed.
            return None if ctypes.get_last_error() else found
        if above in passed:
            return None  # The order changed meanwhile, and this could go round for ever.
        if _swallows_presses(above) and _covers(above, point):
            found.append(above)
        passed.add(above)
        window = above


def _swallows_presses(window: int) -> bool:
    """Whether it is a disabled window that takes presses, and does nothing with them."""
    if user32.IsWindowEnabled(window) or user32.IsIconic(window) or not is_there(window):
        return False
    style = user32.GetWindowLongW(window, GWL_EXSTYLE)
    return bool(style & LETS_CLICKS_THROUGH != LETS_CLICKS_THROUGH)


def _covers(window: int, point: Point) -> bool:
    """With its invisible border, because that takes presses too."""
    rect = wintypes.RECT()
    if not user32.GetWindowRect(window, ctypes.byref(rect)):
        return False  # It has just closed.
    return point in Area(rect.left, rect.top, rect.right, rect.bottom)


def _owner_of_menu(menu: int) -> int | None:
    """The window that a classic menu is of. The menu itself does not say."""
    thread = _thread_of(menu)
    if not thread:
        return None  # It has just closed.
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    if user32.GetGUIThreadInfo(thread, ctypes.byref(info)):
        opener = info.hwndMenuOwner
        if opener and user32.IsWindowVisible(opener):
            owner: int | None = user32.GetAncestor(opener, GA_ROOTOWNER)
            return owner
    # Some programs open menus from a hidden window. The window in use stays in front meanwhile.
    front = front_window()
    return front if front and _thread_of(front) == thread else None


def _thread_of(window: int) -> int:
    """0 if it has closed."""
    thread: int = user32.GetWindowThreadProcessId(window, None)
    return thread


def _class(window: int) -> str:
    name = ctypes.create_unicode_buffer(LONGEST_CLASS)
    user32.GetClassNameW(window, name, len(name))
    return name.value
