"""Which App a window belongs to, and what can be done with one window, through Win32."""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_of_apps only works on Windows")

import ctypes
import os
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from ctypes import wintypes
from typing import NamedTuple
from uuid import UUID

from ghostcrawler.apps import App
from ghostcrawler.find import FindError
from ghostcrawler.geometry import Area
from ghostcrawler.windows import INPUT, INPUT_MOUSE
from ghostcrawler.windows_list import WNDENUMPROC

GA_ROOTOWNER = 3
SW_RESTORE = 9
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x8
TokenElevation = 20
VT_LPWSTR = 31
LONGEST_PATH = 32768
LONGEST_ID = 256
STORE_CONTENT = "Windows.UI.Core.CoreWindow"
"""The class of what a Store App puts inside a window that Windows makes for it."""


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", ctypes.c_char * 16), ("pid", wintypes.DWORD)]


def property_key(fmtid: str, pid: int) -> PROPERTYKEY:
    return PROPERTYKEY(UUID(fmtid).bytes_le, pid)


class PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", wintypes.USHORT),
        ("reserved", wintypes.WORD * 3),
        ("text", ctypes.c_void_p),
        ("more", ctypes.c_void_p),
    ]


IID_IPropertyStore = ctypes.create_string_buffer(
    UUID("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99").bytes_le, 16
)
PKEY_AppUserModel_ID = property_key("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3", 5)

# Private handles, so these signatures do not affect other users of ctypes.windll.
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.EnumChildWindows.argtypes = [wintypes.HWND, WNDENUMPROC, wintypes.LPARAM]
user32.EnumChildWindows.restype = wintypes.BOOL
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetLastActivePopup.argtypes = [wintypes.HWND]
user32.GetLastActivePopup.restype = wintypes.HWND
user32.IsWindowEnabled.argtypes = [wintypes.HWND]
user32.IsWindowEnabled.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindowAsync.restype = wintypes.BOOL
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.GetApplicationUserModelId.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(wintypes.UINT),
    wintypes.LPWSTR,
]
kernel32.GetApplicationUserModelId.restype = ctypes.c_long
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
advapi32.OpenProcessToken.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.HANDLE),
]
advapi32.OpenProcessToken.restype = wintypes.BOOL
advapi32.GetTokenInformation.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
]
advapi32.GetTokenInformation.restype = wintypes.BOOL
shell32 = ctypes.WinDLL("shell32")
shell32.SHGetPropertyStoreForWindow.argtypes = [
    wintypes.HWND,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
]
shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long
ole32 = ctypes.WinDLL("ole32")
ole32.PropVariantClear.argtypes = [ctypes.POINTER(PROPVARIANT)]
ole32.PropVariantClear.restype = ctypes.c_long

# Methods of COM objects, by their place in the object's table.
_release = ctypes.WINFUNCTYPE(wintypes.ULONG)(2, "Release")
_get_value = ctypes.WINFUNCTYPE(
    ctypes.HRESULT, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT)
)(5, "GetValue")


class WindowIds(NamedTuple):
    """Everything that can say which App a window belongs to. Each can be missing."""

    own: str = ""
    """The App's id that a program put on this one window."""
    process: str = ""
    """The id of the App that the window's process is."""
    inside: str = ""
    """The same for what is inside it, because the window of a Store App is Windows' own."""
    program: str = ""
    """The path of the process's program."""


def belongs(ids: WindowIds, app: App, program: str, known: Sequence[App]) -> bool:
    """Whether a window with these ids is of this one of the known Apps, by the first that says so.

    program is the path of the one that the App starts, if it is known.
    """
    for app_id in filter(None, ids[:3]):
        whole = app_id.casefold()
        # A browser adds more to it, such as the profile. The longest id that fits is the App,
        # because a website that was installed as an App can start with the browser's own id.
        fitting = [each for each in known if f"{whole}.".startswith(f"{each.id.casefold()}.")]
        if fitting:
            longest = max(len(each.id) for each in fitting)
            return app in fitting and len(app.id) == longest
    return bool(ids.program) and os.path.normcase(ids.program) in (
        os.path.normcase(app.location),
        os.path.normcase(program),
    )


def ids_of(window: int) -> WindowIds:
    """This thread must already be prepared for using COM."""
    process = _process_of(window)
    inside = next((each for each in _children(window) if _class(each) == STORE_CONTENT), None)
    return WindowIds(
        own=_own_id(window),
        process=_process_id(process),
        inside=_process_id(_process_of(inside)) if inside else "",
        program=_program(process),
    )


def front_window() -> int | None:
    """The window in front, or the one that it belongs to if it is a dialog.

    A menu does not matter, because its window stays in front.
    """
    window = user32.GetForegroundWindow()
    return (user32.GetAncestor(window, GA_ROOTOWNER) or window) if window else None


def is_minimised(window: int) -> bool:
    return bool(user32.IsIconic(window))


def restore(window: int) -> None:
    # Not ShowWindow, which would wait for a window that hangs.
    user32.ShowWindowAsync(window, SW_RESTORE)


def put_in_front(window: int) -> None:
    """Ask Windows. What it answers does not say whether the window comes."""
    if not user32.IsWindowEnabled(window):  # It has a dialog that must be answered first.
        window = user32.GetLastActivePopup(window) or window
    if not user32.SetForegroundWindow(window):
        # Windows refuses once the user has clicked in another window, as they may during the
        # countdown of the GUI. It allows whoever gave the last input, so give one that does
        # nothing: no movement and no button.
        nothing = INPUT(type=INPUT_MOUSE)
        user32.SendInput(1, ctypes.byref(nothing), ctypes.sizeof(INPUT))
        user32.SetForegroundWindow(window)


def has_more_rights(window: int) -> bool:
    """Whether its process runs as administrator and this one does not, or Windows will not say."""
    with _opened(_process_of(window)) as process:
        elevated = _is_elevated(process) if process else None
    if elevated is None:
        return True
    return elevated and not _is_elevated(wintypes.HANDLE(-1))  # -1 is this process.


def _is_elevated(process: wintypes.HANDLE | int) -> bool | None:
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
        return None
    try:
        elevated, size = wintypes.DWORD(), wintypes.DWORD()
        if not advapi32.GetTokenInformation(
            token, TokenElevation, ctypes.byref(elevated), ctypes.sizeof(elevated), ctypes.byref(size)
        ):
            return None
        return bool(elevated.value)
    finally:
        kernel32.CloseHandle(token)


@contextmanager
def _opened(process: int) -> Iterator[int | None]:
    """A handle to a process, or None if Windows refuses."""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, process)
    try:
        yield handle
    finally:
        if handle:
            kernel32.CloseHandle(handle)


def _process_of(window: int) -> int:
    process = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(process))
    return process.value


def _process_id(process: int) -> str:
    """The App's id of a process. Only Store Apps have one there."""
    with _opened(process) as handle:
        app_id = ctypes.create_unicode_buffer(LONGEST_ID)
        size = wintypes.UINT(len(app_id))
        if not handle or kernel32.GetApplicationUserModelId(handle, ctypes.byref(size), app_id):
            return ""
        return app_id.value


def _program(process: int) -> str:
    with _opened(process) as handle:
        path = ctypes.create_unicode_buffer(LONGEST_PATH)
        size = wintypes.DWORD(len(path))
        if not handle or not kernel32.QueryFullProcessImageNameW(
            handle, 0, path, ctypes.byref(size)
        ):
            return ""
        return path.value


def chrome_content(process: int) -> Area:
    """The foreground Chrome's render surface, or its graphics surface including the toolbar."""
    window = user32.GetForegroundWindow()
    if not window or _process_of(window) != process or _class(window) != "Chrome_WidgetWin_1":
        raise FindError("Bring GhostCrawler's Chrome window to the front")
    visible = [child for child in _children(window) if user32.IsWindowVisible(child)]
    children = [child for child in visible if _class(child) == "Chrome_RenderWidgetHostHWND"]
    if not children:
        children = [child for child in visible if _class(child) == "Intermediate D3D Window"]
    rect = wintypes.RECT()
    if len(children) != 1 or not user32.GetWindowRect(children[0], ctypes.byref(rect)):
        raise FindError("Cannot identify one visible Chrome page")
    return Area(rect.left, rect.top, rect.right, rect.bottom)


def _children(window: int) -> Sequence[int]:
    found: list[int] = []

    def record(child: int, _: int) -> bool:
        found.append(child)
        return True

    user32.EnumChildWindows(window, WNDENUMPROC(record), 0)  # What it returns means nothing.
    return found


def _class(window: int) -> str:
    name = ctypes.create_unicode_buffer(LONGEST_ID)
    user32.GetClassNameW(window, name, len(name))
    return name.value


def _own_id(window: int) -> str:
    store = ctypes.c_void_p()
    if shell32.SHGetPropertyStoreForWindow(window, IID_IPropertyStore, ctypes.byref(store)) < 0:
        return ""
    value = PROPVARIANT()
    try:
        _get_value(store, ctypes.byref(PKEY_AppUserModel_ID), ctypes.byref(value))
        return ctypes.wstring_at(value.text) if value.vt == VT_LPWSTR and value.text else ""
    except OSError:
        return ""  # The window may have gone meanwhile.
    finally:
        ole32.PropVariantClear(ctypes.byref(value))
        _release(store)
