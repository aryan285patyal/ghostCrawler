"""The real keyboard, through Win32."""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_keyboard only works on Windows")

import ctypes
from ctypes import wintypes

from ghostcrawler.keyboard import Window
from ghostcrawler.windows import INPUT, KEYBDINPUT

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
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
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int


class WindowsKeyboardBackend:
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
