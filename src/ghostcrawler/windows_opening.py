"""Starting an App and noticing whether a window responds, through Win32."""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_opening only works on Windows")

import ctypes
from ctypes import wintypes

SEE_MASK_IDLIST = 0x4
SEE_MASK_NOASYNC = 0x100
SEE_MASK_FLAG_NO_UI = 0x400
SW_SHOWNORMAL = 1
WM_NULL = 0
SMTO_ABORTIFHUNG = 0x2
RESPONSE_TIMEOUT_MS = 200


class SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("fMask", wintypes.ULONG),
        ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR),
        ("lpFile", wintypes.LPCWSTR),
        ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR),
        ("nShow", ctypes.c_int),
        ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", wintypes.LPCWSTR),
        ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD),
        ("hIcon", wintypes.HANDLE),
        ("hProcess", wintypes.HANDLE),
    ]


# Private handles, so these signatures do not affect other users of ctypes.windll.
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
shell32.SHParseDisplayName.argtypes = [
    wintypes.LPCWSTR,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.ULONG,
    ctypes.POINTER(wintypes.ULONG),
]
shell32.SHParseDisplayName.restype = ctypes.HRESULT
shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
shell32.ShellExecuteExW.restype = wintypes.BOOL
ole32 = ctypes.WinDLL("ole32")
ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
ole32.CoTaskMemFree.restype = None
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.c_void_p,
]
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t


def execute(asked: SHELLEXECUTEINFOW) -> None:
    if not shell32.ShellExecuteExW(ctypes.byref(asked)):
        raise ctypes.WinError(ctypes.get_last_error())


class StartMenuItem:
    """An App's item in the Start menu, by the App's id. Raises OSError if there is none.

    Like everything here, it is used by a thread that is prepared for COM.
    """

    def __init__(self, app_id: str) -> None:
        self._list = ctypes.c_void_p()
        # The id is never run as a command: it only says which item is meant.
        shell32.SHParseDisplayName(
            rf"shell:AppsFolder\{app_id}", None, ctypes.byref(self._list), 0, None
        )

    def start(self) -> None:
        """As a click on it does. Returns once Windows has done so, which can take a while.

        Which process that gives means nothing, because an App that is already running often
        opens the window itself.
        """
        asked = SHELLEXECUTEINFOW(
            cbSize=ctypes.sizeof(SHELLEXECUTEINFOW),
            # NOASYNC because the thread may end straight after. NO_UI because errors are raised.
            fMask=SEE_MASK_IDLIST | SEE_MASK_NOASYNC | SEE_MASK_FLAG_NO_UI,
            nShow=SW_SHOWNORMAL,
            lpIDList=self._list,
        )
        execute(asked)

    def free(self) -> None:
        ole32.CoTaskMemFree(self._list)


def start(app_id: str) -> None:
    item = StartMenuItem(app_id)
    try:
        item.start()
    finally:
        item.free()


def is_responding(window: int) -> bool:
    """Not IsHungAppWindow, which takes 5 seconds to notice."""
    return bool(
        user32.SendMessageTimeoutW(
            window, WM_NULL, 0, 0, SMTO_ABORTIFHUNG, RESPONSE_TIMEOUT_MS, None
        )
    )
