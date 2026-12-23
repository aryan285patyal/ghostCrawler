"""The real keyboard, through Win32."""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_keyboard only works on Windows")

import ctypes
from ctypes import wintypes
from functools import partial

from ghostcrawler.keyboard import Window
from ghostcrawler.keys import KEY_CODES
from ghostcrawler.windows import INPUT, KEYBDINPUT, press_until_released, release_as_pressed

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_EXTENDEDKEY = 0x0001
EXTENDED = {
    *("left", "right", "up", "down", "home", "end", "pageup", "pagedown", "insert", "delete"),
    "win",
}
"""Keys marked as not being those of the number pad, which have the same numbers."""
TYPED_WITH_A_KEY = {"\n": KEY_CODES["enter"], "\t": KEY_CODES["tab"]}
"""Characters that are typed with a key of their own: Enter and Tab."""

# A private handle, so these signatures do not affect other users of ctypes.windll.
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
user32.GetKeyboardLayout.restype = ctypes.c_void_p
user32.VkKeyScanExW.argtypes = [wintypes.WCHAR, ctypes.c_void_p]
user32.VkKeyScanExW.restype = ctypes.c_short
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int


Event = tuple[int, int, int]
"""A key's number, its scan code and its flags."""


class WindowsKeyboardBackend:
    def type_character(self, character: str) -> None:
        if key := TYPED_WITH_A_KEY.get(character):
            codes = [(key, user32.MapVirtualKeyW(key, 0), 0)]
        else:
            # Sent as the character itself, so the keyboard layout does not matter. Those
            # outside the first 65,536, such as emoji, are sent as two halves.
            halves = memoryview(character.encode("utf-16-le")).cast("H")
            codes = [(0, half, KEYEVENTF_UNICODE) for half in halves]
        # Down and up are sent together, so no key can be left pressed.
        _send([(key, scan, flags | up) for key, scan, flags in codes for up in (0, KEYEVENTF_KEYUP)])

    def press(self, keys: tuple[str, ...]) -> None:
        down = _events(keys)
        press_until_released(keys, partial(_send, down), partial(_send, _reversed(down)))

    def release(self, keys: tuple[str, ...]) -> None:
        release_as_pressed(keys, lambda: None)

    def front_window(self) -> Window | None:
        window = user32.GetForegroundWindow()
        if not window:
            return None
        title = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(window, title, len(title))
        # A long one is cut short, which can leave half a character at the end.
        whole = title.value.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
        return Window(window, whole)


def _events(keys: tuple[str, ...]) -> list[Event]:
    """What pressing the keys sends, in order."""
    names = list(keys)
    codes = dict(KEY_CODES)
    character = keys[-1]
    # Some layouts, such as the French one, need shift for a digit. A shortcut means the key itself.
    if character not in codes or (character.isdigit() and len(keys) == 1):
        window = user32.GetForegroundWindow()
        layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(window, None))
        found = user32.VkKeyScanExW(character, layout)
        if found == -1:
            raise OSError(f"The keyboard layout has no key for {character}")
        codes[character] = found & 0xFF
        # The rest says which keys the layout needs down for it: 1 is shift, 2 ctrl and 4 alt.
        needed = [name for bit, name in ((2, "ctrl"), (1, "shift"), (4, "alt")) if found >> 8 & bit]
        names[-1:-1] = [name for name in needed if name not in keys]
    return [
        (
            codes[name],
            user32.MapVirtualKeyW(codes[name], 0),
            KEYEVENTF_EXTENDEDKEY if name in EXTENDED else 0,
        )
        for name in names
    ]


def _reversed(down: list[Event]) -> list[Event]:
    return [(key, scan, flags | KEYEVENTF_KEYUP) for key, scan, flags in reversed(down)]


def _send(events: list[Event]) -> None:
    inputs = [
        INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=key, wScan=scan, dwFlags=flags))
        for key, scan, flags in events
    ]
    batch = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), batch, ctypes.sizeof(INPUT)) != len(inputs):
        code = ctypes.get_last_error()
        raise OSError(f"Windows did not accept the keyboard input (error code {code})")
