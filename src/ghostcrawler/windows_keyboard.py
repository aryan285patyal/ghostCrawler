"""The real keyboard, through Win32."""

import atexit
import sys
import threading

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_keyboard only works on Windows")

import ctypes
from ctypes import wintypes

from ghostcrawler.keyboard import Window
from ghostcrawler.key_names import MODIFIERS, NAMED_KEYS
from ghostcrawler.windows import INPUT, KEYBDINPUT

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
CTRL_C_EVENT = 0
KEYS = {"\n": 0x0D, "\t": 0x09}
"""Characters that are typed with a key of their own: Enter and Tab."""

# A private handle, so these signatures do not affect other users of ctypes.windll.
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
user32.GetKeyboardLayout.restype = wintypes.HANDLE
user32.VkKeyScanExW.argtypes = [wintypes.WCHAR, wintypes.HANDLE]
user32.VkKeyScanExW.restype = ctypes.c_short
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int


class WindowsKeyboardBackend:
    def press_chord(self, keys: tuple[str, ...]) -> None:
        virtual_keys = _virtual_keys(keys)
        downs = [_key_event(key, 0) for key in virtual_keys]
        ups = [_key_event(key, KEYEVENTF_KEYUP) for key in reversed(virtual_keys)]
        # Keep each shortcut in a single SendInput call so errors or interrupts cannot
        # interrupt it between down and up. A short send still needs explicit cleanup.
        with _sending:
            if not _exit_handler_installed:
                raise OSError("Windows did not install the shortcut cleanup handler")
            if _ending:
                raise OSError("Windows is closing the keyboard session")
            _release_pending()
            if _pending:
                raise OSError("Windows did not release the earlier shortcut")
            _pending[:] = ups
            try:
                count = _send(downs + ups)
                if count == len(downs) + len(ups):
                    _pending.clear()
                    return
                code = ctypes.get_last_error()
                # The accepted prefix may end partway through the downs or the ups.
                if count < len(downs):
                    _pending[:] = ups[len(downs) - count:]
                else:
                    _pending[:] = ups[count - len(downs):]
                raise OSError(f"Windows did not accept the shortcut (error code {code})")
            finally:
                _release_pending()

    def type_character(self, character: str) -> None:
        if key := KEYS.get(character):
            codes = [(key, user32.MapVirtualKeyW(key, 0), 0)]
        else:
            # Sent as the character itself, so the keyboard layout does not matter. Those
            # outside the first 65,536, such as emoji, are sent as two halves.
            halves = memoryview(character.encode("utf-16-le")).cast("H")
            codes = [(0, half, KEYEVENTF_UNICODE) for half in halves]
        # Down and up are sent together, so no key can be left pressed.
        events = [
            INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=key, wScan=scan, dwFlags=flags | up))
            for key, scan, flags in codes
            for up in (0, KEYEVENTF_KEYUP)
        ]
        batch = (INPUT * len(events))(*events)
        if user32.SendInput(len(events), batch, ctypes.sizeof(INPUT)) != len(events):
            code = ctypes.get_last_error()
            raise OSError(f"Windows did not accept the keyboard input (error code {code})")

    def front_window(self) -> Window | None:
        window = user32.GetForegroundWindow()
        if not window:
            return None
        title = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(window, title, len(title))
        # A long one is cut short, which can leave half a character at the end.
        whole = title.value.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
        return Window(window, whole)


def _virtual_keys(keys: tuple[str, ...]) -> list[int]:
    codes = [NAMED_KEYS[key] for key in keys[:-1]]
    last = keys[-1]
    if last in NAMED_KEYS:
        code = NAMED_KEYS[last]
    elif len(last) == 1 and last.isalnum():
        code = ord(last.upper())
    else:
        foreground = user32.GetForegroundWindow()
        thread = user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
        layout = user32.GetKeyboardLayout(thread)
        symbol = "+" if last == "plus" else last
        mapped = user32.VkKeyScanExW(symbol, layout)
        if mapped == -1 or mapped >> 8 & ~7:
            raise OSError(f"The front window's keyboard layout cannot press {symbol!r}")
        for bit, name in enumerate(("shift", "ctrl", "alt")):
            extra = MODIFIERS[name]
            if mapped >> 8 & (1 << bit) and extra not in codes:
                codes.append(extra)
        code = mapped & 0xFF
    return [*codes, code]


def _key_event(key: int, flags: int) -> INPUT:
    # MAPVK_VK_TO_VSC_EX returns the extended prefix in the high byte when needed.
    scan = user32.MapVirtualKeyW(key, 4)
    if scan >> 8 == 0xE0:
        flags |= KEYEVENTF_EXTENDEDKEY
    return INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=key, wScan=scan & 0xFF, dwFlags=flags))


def _send(events: list[INPUT]) -> int:
    batch = (INPUT * len(events))(*events)
    sent: int = user32.SendInput(len(events), batch, ctypes.sizeof(INPUT))
    return sent


_sending = threading.RLock()
_pending: list[INPUT] = []
_ending = False


def _release_pending() -> None:
    # A short SendInput can also happen during cleanup. Retry the unsent
    # suffix without pressing any keys again.
    for _ in range(3):
        if not _pending:
            return
        del _pending[:_send(_pending)]


@atexit.register
def _release_at_exit() -> None:
    with _sending:
        _release_pending()


def _release_at_console_exit(event: int) -> bool:
    global _ending
    if event != CTRL_C_EVENT:  # Python handles Ctrl+C, including the finally block.
        with _sending:
            _ending = True
            _release_pending()
    return False


_exit_handler = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)(_release_at_console_exit)
_exit_handler_installed = bool(
    ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(_exit_handler, True)
)
