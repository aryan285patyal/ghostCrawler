"""The real Apps, through the Windows shell."""

import sys

if sys.platform != "win32":
    raise ImportError("ghostcrawler.windows_apps only works on Windows")

import ctypes
import os
import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
from typing import NamedTuple
from uuid import UUID

from ghostcrawler.apps import App, AppWindow, AtPoint, Profile
from ghostcrawler.browser_profiles import profiles_folder, read_profiles
from ghostcrawler.geometry import Area, Point
from ghostcrawler.windows_at_point import at_point
from ghostcrawler.windows_closing import ask_to_close, is_blocked
from ghostcrawler.windows_list import area_of, is_there, ordinary_windows, title_of
from ghostcrawler.windows_of_apps import (
    PROPERTYKEY,
    belongs,
    front_window,
    has_more_rights,
    ids_of,
    is_minimised,
    property_key,
    put_in_front,
    restore,
)
from ghostcrawler.windows_open_with import require_takes, start_program, start_store_app
from ghostcrawler.windows_opening import is_responding, start
from ghostcrawler.windows_sizing import is_maximised, maximise, place, room_around

COINIT_APARTMENTTHREADED = 0x2
RPC_E_CHANGED_MODE = -0x7FFEFEFA
SIGDN_NORMALDISPLAY = 0
SIGDN_PARENTRELATIVEPARSING = -0x7FFE7FFF


def _guid(text: str) -> ctypes.Array[ctypes.c_char]:
    return ctypes.create_string_buffer(UUID(text).bytes_le, 16)


BHID_EnumItems = _guid("94f60519-2850-4924-aa5a-d15e84868039")
IID_IEnumShellItems = _guid("70629033-e363-4a28-a567-0db78006e6d7")
IID_IShellItem = _guid("43826d1e-e718-42ee-bc55-a1e261c37bfe")
IID_IShellItem2 = _guid("7e9fb0d3-919f-4307-ab2e-9b1860310c93")
PKEY_Link_TargetParsingPath = property_key("b9b4b3fc-2b51-4a42-b5d8-324146afcf25", 2)
PKEY_Link_Arguments = property_key("436f2667-14e2-4feb-b30a-146c53b5b674", 100)

# Private handles, so these signatures do not affect other users of ctypes.windll.
ole32 = ctypes.WinDLL("ole32")
ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
ole32.CoInitializeEx.restype = ctypes.c_long
ole32.CoUninitialize.argtypes = []
ole32.CoUninitialize.restype = None
ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
ole32.CoTaskMemFree.restype = None
shell32 = ctypes.WinDLL("shell32")
shell32.SHCreateItemFromParsingName.argtypes = [
    wintypes.LPCWSTR,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
]
shell32.SHCreateItemFromParsingName.restype = ctypes.HRESULT
shell32.SHGetKnownFolderPath.argtypes = [
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.HANDLE,
    ctypes.POINTER(ctypes.c_void_p),
]
shell32.SHGetKnownFolderPath.restype = ctypes.HRESULT

# Methods of COM objects, by their place in the object's table. Those that give an HRESULT
# raise OSError when it is a failure.
_query_interface = ctypes.WINFUNCTYPE(
    ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
)(0, "QueryInterface")
_release = ctypes.WINFUNCTYPE(wintypes.ULONG)(2, "Release")
_bind_to_handler = ctypes.WINFUNCTYPE(
    ctypes.HRESULT,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
)(3, "BindToHandler")
_get_display_name = ctypes.WINFUNCTYPE(
    ctypes.HRESULT, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)
)(5, "GetDisplayName")
_next = ctypes.WINFUNCTYPE(
    ctypes.HRESULT,
    wintypes.ULONG,
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.POINTER(wintypes.ULONG),
)(3, "Next")
_get_string = ctypes.WINFUNCTYPE(
    ctypes.HRESULT, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(ctypes.c_void_p)
)(17, "GetString")


class WindowsAppsBackend:
    def __init__(self) -> None:
        self._last_listed: Sequence[App] = ()
        self._shortcuts: Mapping[App, _Shortcut] = {}
        self._programs: dict[App, str] = {}
        """The path of the program that each App starts, where that says which App it is."""

    def apps(self) -> Sequence[App]:
        found: list[App] = []
        shortcuts: dict[App, _Shortcut] = {}
        with _com():
            # The folder behind the Start menu's own list, with ordinary and Store Apps alike.
            folder = ctypes.c_void_p()
            shell32.SHCreateItemFromParsingName(
                "shell:AppsFolder", None, IID_IShellItem, ctypes.byref(folder)
            )
            with _released(folder):
                items = ctypes.c_void_p()
                _bind_to_handler(
                    folder, None, BHID_EnumItems, IID_IEnumShellItems, ctypes.byref(items)
                )
            with _released(items):
                while item := _next_item(items):
                    with _released(item):
                        app_id = _name(item, SIGDN_PARENTRELATIVEPARSING)
                        name = _name(item, SIGDN_NORMALDISPLAY)
                        app = App(name, app_id, location(app_id))
                        found.append(app)
                        shortcuts[app] = _shortcut(item)
        self._last_listed, self._programs = found, _telling_programs(shortcuts)
        self._shortcuts = shortcuts
        return found

    def open_app(self, app: App) -> None:
        with _com():
            start(app.id)

    def profiles(self, app: App) -> Sequence[Profile]:
        folder = profiles_folder(*self._shortcut_of(app))
        return read_profiles(Path(os.environ["LOCALAPPDATA"]) / folder) if folder else []

    def open_app_with(self, app: App, profile: Profile | None, value: str | None) -> None:
        # An item in the Start menu cannot be given anything, so its program is started instead.
        shortcut = self._shortcut_of(app)
        if profiles_folder(*shortcut):
            options = [f"--profile-directory={profile.id}"] if profile else []
            start_program(shortcut.program, [*options, "--new-window", *([value] if value else [])])
        elif profile or value is None:
            raise OSError("It has no profiles to choose from")
        elif not shortcut.program:
            with _com():
                start_store_app(app.id, value)
        elif shortcut.arguments:
            raise OSError(
                "It cannot be given anything to open, because its item in the Start menu starts "
                "it with options of its own"
            )
        else:
            require_takes(shortcut.program, value)
            start_program(shortcut.program, [value])

    def _shortcut_of(self, app: App) -> "_Shortcut":
        if app not in self._shortcuts:
            self.apps()
        return self._shortcuts.get(app, _Shortcut("", ""))

    def is_responding(self, window: AppWindow) -> bool:
        return is_responding(window.id)

    def windows(self, app: App) -> Sequence[AppWindow]:
        # Every App is needed, because a window can belong to another more exactly.
        known = self._last_listed or self.apps()
        program = self._programs.get(app, "")
        with _com():
            return [
                AppWindow(window, title_of(window))
                for window in ordinary_windows()
                if belongs(ids_of(window), app, program, known)
            ]

    def front_window(self) -> AppWindow | None:
        window = front_window()
        return AppWindow(window, title_of(window)) if window else None

    def at_point(self, point: Point) -> AtPoint | None:
        return at_point(point)

    def is_showing(self, window: AppWindow) -> bool:
        return is_there(window.id)

    def is_minimised(self, window: AppWindow) -> bool:
        return is_minimised(window.id)

    def visible_area(self, window: AppWindow) -> Area:
        area = area_of(window.id)
        if not area:
            raise OSError(f'Windows does not say where the window "{window.title}" is')
        return area

    def is_maximised(self, window: AppWindow) -> bool:
        return is_maximised(window.id)

    def maximise(self, window: AppWindow) -> None:
        maximise(window.id)

    def room(self, window: AppWindow) -> Area:
        return room_around(window.id)

    def place(self, window: AppWindow, area: Area) -> None:
        place(window.id, area)

    def has_more_rights(self, window: AppWindow) -> bool:
        return has_more_rights(window.id)

    def restore(self, window: AppWindow) -> None:
        restore(window.id)

    def bring_to_front(self, window: AppWindow) -> None:
        put_in_front(window.id)

    def is_blocked(self, window: AppWindow) -> bool:
        return is_blocked(window.id)

    def ask_to_close(self, window: AppWindow) -> None:
        ask_to_close(window.id)


def location(app_id: str) -> str:
    """What an App's id says about where it is, in a form to show to the user."""
    scheme, is_address, rest = app_id.partition("://")
    if is_address:
        # Only the site, because the rest can contain a sign-in code.
        site = re.split(r"[/\\?#]", rest)[0].rpartition("@")[2]
        return f"{scheme}://{site}"
    # Folders such as Program Files are given as a code in braces.
    if in_folder := re.fullmatch(r"(\{[0-9A-Fa-f-]{36}\})(\\.*)", app_id):
        folder = ctypes.c_void_p()
        try:
            shell32.SHGetKnownFolderPath(_guid(in_folder[1]), 0, None, ctypes.byref(folder))
        except (OSError, ValueError):
            return app_id  # Not a folder on this PC, or not a code at all.
        return _taken(folder) + in_folder[2]
    return app_id


@contextmanager
def _com() -> Iterator[None]:
    """Prepare this thread for using COM, unless something such as the GUI already has."""
    result = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    if result < 0 and result != RPC_E_CHANGED_MODE:
        raise ctypes.WinError(result)
    try:
        yield
    finally:
        if result >= 0:
            ole32.CoUninitialize()


@contextmanager
def _released(com_object: ctypes.c_void_p) -> Iterator[None]:
    try:
        yield
    finally:
        _release(com_object)


def _next_item(items: ctypes.c_void_p) -> ctypes.c_void_p | None:
    item = ctypes.c_void_p()
    _next(items, 1, ctypes.byref(item), None)
    return item if item else None


def _name(item: ctypes.c_void_p, kind: int) -> str:
    text = ctypes.c_void_p()
    _get_display_name(item, kind, ctypes.byref(text))
    return _taken(text)


class _Shortcut(NamedTuple):
    program: str
    """The path of the program it starts, or nothing if it is not one for a program."""
    arguments: str


def _shortcut(item: ctypes.c_void_p) -> _Shortcut:
    whole = ctypes.c_void_p()
    _query_interface(item, IID_IShellItem2, ctypes.byref(whole))
    with _released(whole):
        return _Shortcut(
            os.path.normcase(_text(whole, PKEY_Link_TargetParsingPath)),
            _text(whole, PKEY_Link_Arguments),
        )


def _telling_programs(shortcuts: Mapping[App, _Shortcut]) -> dict[App, str]:
    """The program of each App, except where it can be something else for another one.

    With arguments one program can be several Apps, as the command prompt is.
    """
    users = Counter(shortcut.program for shortcut in shortcuts.values())
    return {
        app: shortcut.program
        for app, shortcut in shortcuts.items()
        if not shortcut.arguments or users[shortcut.program] == 1
    }


def _text(item: ctypes.c_void_p, key: PROPERTYKEY) -> str:
    text = ctypes.c_void_p()
    try:
        _get_string(item, ctypes.byref(key), ctypes.byref(text))
    except OSError:
        return ""  # It has none.
    return _taken(text)


def _taken(text: ctypes.c_void_p) -> str:
    """A text that Windows made for us, which is ours to free."""
    try:
        return ctypes.wstring_at(text.value or 0)
    finally:
        ole32.CoTaskMemFree(text)
