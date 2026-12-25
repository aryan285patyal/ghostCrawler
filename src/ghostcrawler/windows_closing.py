"""Asking one window to close, through Win32."""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_closing only works on Windows")

import ctypes
from ctypes import wintypes

WM_CLOSE = 0x0010

# A private handle, so these signatures do not affect other users of ctypes.windll.
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.IsWindowEnabled.argtypes = [wintypes.HWND]
user32.IsWindowEnabled.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL


def is_blocked(window: int) -> bool:
    return not user32.IsWindowEnabled(window)


def ask_to_close(window: int) -> None:
    # Not SendMessage, which would wait until a question is answered.
    if not user32.PostMessageW(window, WM_CLOSE, 0, 0):
        raise ctypes.WinError(ctypes.get_last_error())
