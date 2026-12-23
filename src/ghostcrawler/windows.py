"""The real mouse and screen, through Win32."""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows only works on Windows")

import atexit
import ctypes
import threading
import time
from collections.abc import Callable, Hashable, Sequence
from ctypes import wintypes
from functools import partial
from typing import TYPE_CHECKING

from ghostcrawler.backend import StopCheck, pause
from ghostcrawler.geometry import Area, Point, to_absolute
from ghostcrawler.screen import crop
from ghostcrawler.settings import Button

if TYPE_CHECKING:
    from PIL import Image

INPUT_MOUSE = 0
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000

CTRL_C_EVENT = 0
CTRL_CLOSE_EVENT = 2

VK_ESCAPE = 0x1B
LOOK_EVERY_S = 0.005
"""A quick tap of a key lasts several times longer than this."""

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


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MouseOrKeyboard(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("either",)
    _fields_ = [("type", wintypes.DWORD), ("either", _MouseOrKeyboard)]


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

user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short


class WindowsMouseBackend:
    def __init__(self) -> None:
        _use_physical_pixels()

    def monitors(self) -> Sequence[Area]:
        return _monitors()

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
        down, up = _press_and_release(button)
        press_until_released(button, partial(_send, down), partial(_send, up))

    def release(self, button: Button) -> None:
        _, up = _press_and_release(button)
        release_as_pressed(button, partial(_send, up))

    def wait(self, seconds: float, check: StopCheck) -> None:
        pause(seconds, check)

    def escape_pressed(self) -> bool:
        _escape.watch()
        return _escape.pressed_since_last_asked()


class _KeyWatch:
    """Remembers whether a key has been down, by looking often in the background.

    GetAsyncKeyState has a flag for "pressed since you last asked", but Windows says not to rely
    on it, and Windows 11 does not always set it.
    """

    def __init__(self, key: int) -> None:
        self._key = key
        self._pressed = threading.Event()
        self._starting = threading.Lock()
        self._thread: threading.Thread | None = None

    def watch(self) -> None:
        """Start looking, if that has not been done already. It goes on until the program ends."""
        with self._starting:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._look, daemon=True)
                self._thread.start()

    def pressed_since_last_asked(self) -> bool:
        if self._pressed.is_set():
            self._pressed.clear()  # Only now, so that a press at this very moment is kept.
            return True
        return self._is_down()

    def _is_down(self) -> bool:
        down: bool = user32.GetAsyncKeyState(self._key) < 0  # The top bit makes it negative.
        return down

    def _look(self) -> None:
        while True:
            if self._is_down():
                self._pressed.set()
            time.sleep(LOOK_EVERY_S)


_escape = _KeyWatch(VK_ESCAPE)


class WindowsScreen:
    def __init__(self) -> None:
        _use_physical_pixels()

    def monitors(self) -> Sequence[Area]:
        return _monitors()

    def grab(self, area: Area) -> "Image.Image":
        from PIL import ImageGrab  # Slow to load, and the mouse does not need it.

        desktop = _virtual_desktop()
        image = ImageGrab.grab(all_screens=True, include_layered_windows=True)
        if desktop != _virtual_desktop():
            raise OSError("The monitors changed during the screenshot. Try again")
        # Cropping would quietly fill whatever is missing with black.
        if image.size != (desktop.width, desktop.height):
            raise OSError(
                f"Windows gave an image of {image.width} by {image.height} pixels for a desktop "
                f"of {desktop.width} by {desktop.height}"
            )
        return crop(image, desktop, area)


def _monitors() -> Sequence[Area]:
    found: list[Area] = []

    def record(_monitor: int, _hdc: int, rect: "ctypes._Pointer[wintypes.RECT]", _: int) -> bool:
        area = rect.contents
        found.append(Area(area.left, area.top, area.right, area.bottom))
        return True

    if not user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(record), 0):
        raise OSError("Windows could not list the monitors")
    return found


def _send(flags: int, dx: int = 0, dy: int = 0) -> None:
    event = INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dx=dx, dy=dy, dwFlags=flags))
    if user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT)) != 1:
        code = ctypes.get_last_error()
        raise OSError(f"Windows did not accept the mouse input (error code {code})")


def _press_and_release(button: Button) -> tuple[int, int]:
    if (button == "left") != _buttons_are_swapped():
        return MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP
    return MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP


def _buttons_are_swapped() -> bool:
    """Windows swaps injected buttons too when the user has swapped them, so that is undone."""
    swapped: bool = user32.GetSystemMetrics(SM_SWAPBUTTON) != 0
    return swapped


_releases: dict[Hashable, Callable[[], None]] = {}
"""How to release each button or shortcut that this program has pressed."""
_ending = False
_pressing = threading.RLock()
"""Held while either of those is used, because `_release_before_exit` runs in its own thread."""


def press_until_released(
    what: Hashable, press: Callable[[], None], release: Callable[[], None]
) -> None:
    """Press something, and make sure that it is released even if the program ends."""
    with _pressing:
        if _ending:
            raise OSError("The program is ending, so nothing more is pressed")
        # Noted first, in case of an interruption just after the press.
        _releases[what] = release
        press()


def release_as_pressed(what: Hashable, otherwise: Callable[[], None]) -> None:
    """Release something the way that was right when it was pressed, if this program did that.

    The buttons may have been swapped since, or the keyboard layout changed.
    """
    with _pressing:
        _releases.get(what, otherwise)()
        _releases.pop(what, None)


@atexit.register
def _release_everything() -> None:
    """Windows keeps a button or key pressed after the program that pressed it has ended."""
    with _pressing:
        for what, release in list(_releases.items()):
            try:
                release()
            except OSError:
                continue  # Nobody is left to tell, and others may still be released.
            del _releases[what]


def _release_before_exit(event: int) -> bool:
    """Called by Windows for Ctrl+Break, or when the terminal is closed or the user signs out.

    Those end the program without running any of its clean-up. Ctrl+C is left to Python.
    """
    global _ending
    if event != CTRL_C_EVENT:
        with _pressing:
            _ending = True
            _release_everything()
    return False  # Carry on ending the program.


# Kept in a variable because Windows goes on using it.
_exit_handler = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)(_release_before_exit)
ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(_exit_handler, True)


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
