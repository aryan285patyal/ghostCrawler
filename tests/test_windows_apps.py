"""Checks the list that Windows gives. It only reads, and never shows a name from this PC."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("needs Windows", allow_module_level=True)

import ctypes
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes

from ghostcrawler.apps import App, AppWindow, AtPoint, real_apps
from ghostcrawler.backend import real_mouse
from ghostcrawler import windows_of_apps, windows_opening
from ghostcrawler.windows import INPUT, INPUT_MOUSE
from ghostcrawler.geometry import Point
from ghostcrawler.windows_apps import _com, location
from ghostcrawler.windows_at_point import covered, name_of
from ghostcrawler.windows_of_apps import WindowIds, belongs, put_in_front
from ghostcrawler.windows_opening import SHELLEXECUTEINFOW, StartMenuItem, is_responding

START_MENU = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; ConvertTo-Json @(Get-StartApps)"


def test_the_list_is_the_one_in_the_start_menu() -> None:
    shown = subprocess.run(
        ["powershell", "-NoProfile", "-Command", START_MENU], capture_output=True, check=True
    )
    expected = {(app["Name"], app["AppID"]) for app in json.loads(shown.stdout.decode("utf-8-sig"))}

    # In a thread of its own, as in the GUI.
    with ThreadPoolExecutor() as threads:
        apps = threads.submit(real_apps().apps).result()

    found = {(app.name, app.id) for app in apps}
    different = len(found ^ expected)  # Only a number, so that a failure shows no names.
    assert different == 0
    nowhere = sum(not app.location for app in apps)
    assert nowhere == 0


@pytest.mark.parametrize(
    ("app_id", "shown"),
    [
        (r"C:\Tools\notes.exe", r"C:\Tools\notes.exe"),
        ("Example.Notes_abc123!App", "Example.Notes_abc123!App"),
        ("https://user:pass@example.com:8080/in?code=secret#x", "https://example.com:8080"),
        ("https://example.com?next=a@b", "https://example.com"),
        # A folder that Windows has a fixed code for: its own one.
        (r"{F38BF404-1D43-42F2-9305-67DE0B28FC23}\notes.exe", rf"{os.environ['WINDIR']}\notes.exe"),
        (
            r"{00000000-0000-0000-0000-000000000001}\notes.exe",
            r"{00000000-0000-0000-0000-000000000001}\notes.exe",
        ),
        (rf"{{{'-' * 36}}}\notes.exe", rf"{{{'-' * 36}}}\notes.exe"),
    ],
)
def test_a_location_can_be_read_and_has_no_secrets(app_id: str, shown: str) -> None:
    assert location(app_id).casefold() == shown.casefold()


NOTES = App("Notes", id="Example.Notes_abc!App", location="Example.Notes_abc!App")
BROWSER = App("Browser", id="Browser", location="Browser")
SITE = App("Site", id="Browser._crx_site", location="Browser._crx_site")
TOOL = App("Tool", id=r"C:\Tools\tool.exe", location=r"C:\Tools\tool.exe")
MADE = App("Made", id="Example.Generated.123", location="Example.Generated.123")
PROGRAMS = {BROWSER: r"C:\Browser\browser.exe", MADE: r"C:\Made\made.exe"}


@pytest.mark.parametrize(
    ("ids", "app"),
    [
        (WindowIds(process="Example.Notes_abc!App", program=r"C:\Store\notes.exe"), NOTES),
        (WindowIds(inside="example.notes_abc!app", program=r"C:\Windows\frame.exe"), NOTES),
        (WindowIds(own="Browser.UserData.Profile1", program=r"C:\Browser\browser.exe"), BROWSER),
        (WindowIds(own="Browser._crx_site.UserData.Profile1"), SITE),
        (WindowIds(own="Browserlike", program=r"C:\Browser\browser.exe"), BROWSER),
        (WindowIds(program=r"c:\tools\TOOL.EXE"), TOOL),
        (WindowIds(own="Unheard.Of", program=r"C:\Made\made.exe"), MADE),
        (WindowIds(own="Unheard.Of", program=r"C:\other.exe"), None),
        (WindowIds(), None),
    ],
)
def test_a_window_belongs_to_one_app(ids: WindowIds, app: App | None) -> None:
    known = [NOTES, BROWSER, SITE, TOOL, MADE]

    found = [each for each in known if belongs(ids, each, PROGRAMS.get(each, ""), known)]

    assert found == ([app] if app else [])


def test_the_windows_that_are_open_can_be_looked_at() -> None:
    real_mouse()  # As before every Action. It has Windows give physical pixels.
    apps = real_apps()

    # None is changed, and no title is shown if this fails.
    front = apps.front_window()
    asked = [
        apps.is_minimised,
        apps.is_maximised,
        apps.has_more_rights,
        apps.is_blocked,
        apps.is_responding,
    ]
    answers = [ask(front) for ask in asked] if front else []
    assert all(isinstance(each, bool) for each in answers)
    if front and not apps.is_minimised(front):
        area = apps.visible_area(front)
        assert area.width > 0 and area.height > 0
    gone = AppWindow(id=0, title="None")
    assert not apps.is_showing(gone) and apps.has_more_rights(gone)
    assert not apps.is_minimised(gone) and not apps.is_responding(gone)
    with pytest.raises(OSError, match="does not say where"):
        apps.visible_area(gone)
    apps.windows(apps.apps()[0])


class RefusingWindows:
    """Stands in for user32, and refuses the first few requests for the front."""

    def __init__(self, refusals: int) -> None:
        self.asked: list[str] = []
        self._refusals = refusals

    def IsWindowEnabled(self, window: int) -> int:
        return 1

    def SetForegroundWindow(self, window: int) -> int:
        self.asked.append("front")
        self._refusals -= 1
        return int(self._refusals < 0)

    def SendInput(self, count: int, event: "ctypes._Pointer[INPUT]", size: int) -> int:
        sent = ctypes.cast(event, ctypes.POINTER(INPUT)).contents
        does_nothing = not any((sent.mi.dx, sent.mi.dy, sent.mi.mouseData, sent.mi.dwFlags))
        assert (count, sent.type, does_nothing) == (1, INPUT_MOUSE, True)
        self.asked.append("empty input")
        return 1


@pytest.mark.parametrize(
    ("refusals", "asked"),
    [(0, ["front"]), (1, ["front", "empty input", "front"]), (9, ["front", "empty input", "front"])],
)
def test_a_refusal_is_answered_once_with_an_input_that_does_nothing(
    monkeypatch: pytest.MonkeyPatch, refusals: int, asked: list[str]
) -> None:
    windows = RefusingWindows(refusals)
    monkeypatch.setattr(windows_of_apps, "user32", windows)

    put_in_front(1)

    assert windows.asked == asked


def test_every_app_can_be_found_to_open_it() -> None:
    apps = real_apps().apps()

    missing = 0
    with _com():
        for app in apps:
            try:
                StartMenuItem(app.id).free()  # Without starting it.
            except OSError:
                missing += 1

    assert missing == 0


class NotStarting:
    """Stands in for shell32. It finds the items, but notes what is to be started instead."""

    def __init__(self) -> None:
        self.asked: list[tuple[object, ...]] = []
        self.SHParseDisplayName = windows_opening.shell32.SHParseDisplayName

    def ShellExecuteExW(self, asked: "ctypes._Pointer[SHELLEXECUTEINFOW]") -> int:
        info = ctypes.cast(asked, ctypes.POINTER(SHELLEXECUTEINFOW)).contents
        assert info.lpIDList and info.cbSize == ctypes.sizeof(SHELLEXECUTEINFOW)
        self.asked.append((info.lpVerb, info.lpFile, info.lpParameters))
        ctypes.set_last_error(1223)  # The user said no.
        return 0


def test_only_an_item_of_the_start_menu_is_ever_started(monkeypatch: pytest.MonkeyPatch) -> None:
    shell = NotStarting()
    monkeypatch.setattr(windows_opening, "shell32", shell)
    apps = real_apps()

    with pytest.raises(OSError):
        apps.open_app(App("None", id="GhostCrawler.Test.None", location="None"))
    assert shell.asked == []

    with pytest.raises(OSError) as refused:
        apps.open_app(apps.apps()[0])
    assert refused.value.winerror == 1223
    assert shell.asked == [(None, None, None)]


def test_a_window_that_is_busy_does_not_respond() -> None:
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        *[ctypes.c_int] * 4,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    only_for_messages = wintypes.HWND(-3)  # So it is on no screen, and in no list of windows.
    window = user32.CreateWindowExW(
        0, "Static", "", 0, 0, 0, 0, 0, only_for_messages, None, None, None
    )
    assert window
    try:
        with ThreadPoolExecutor() as threads:
            assert not threads.submit(is_responding, window).result()  # While this one waits.
            answer = threads.submit(is_responding, window)
            message = wintypes.MSG()
            while not answer.done():
                user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
            assert answer.result()
    finally:
        user32.DestroyWindow(window)


def test_what_is_at_every_part_of_the_screen_can_be_asked() -> None:
    mouse, apps = real_mouse(), real_apps()

    unnamed = 0  # Only a number, so that a failure shows no titles.
    for monitor in mouse.monitors():
        for x in range(monitor.left, monitor.right, 100):
            for y in range(monitor.top, monitor.bottom, 100):
                there = apps.at_point(Point(x, y))
                unnamed += there is not None and not there.name

    assert unnamed == 0
    assert apps.at_point(Point(-100_000, -100_000)) is None


@pytest.mark.parametrize(
    ("kind", "title", "shown"),
    [
        ("Shell_TrayWnd", "", "the taskbar"),
        ("Shell_SecondaryTrayWnd", "", "the taskbar"),
        ("Progman", "Program Manager", "the desktop"),
        ("#32768", "", "a menu"),
        ("Example", "Shopping list", 'the window "Shopping list"'),
        ("Example", "", "a window without a title"),
    ],
)
def test_what_is_in_the_way_has_a_name(kind: str, title: str, shown: str) -> None:
    assert name_of(kind, title) == shown


MINE = AtPoint('the window "Mine"', AppWindow(1, "Mine"))
MY_DIALOG = AtPoint('the window "Find"', AppWindow(1, "Mine"))
OTHER = AtPoint('the window "Other"', AppWindow(2, "Other"))
DESKTOP = AtPoint("the desktop")


@pytest.mark.parametrize("disabled", [[], [MINE], [MINE, MY_DIALOG]])
def test_a_disabled_window_above_its_own_dialog_changes_nothing(disabled: list[AtPoint]) -> None:
    assert covered(MY_DIALOG, disabled) == MY_DIALOG


@pytest.mark.parametrize(
    ("there", "disabled"),
    [(MINE, [OTHER]), (OTHER, [MINE]), (MINE, [MINE, OTHER]), (DESKTOP, [MINE]), (MINE, [DESKTOP])],
)
def test_a_disabled_window_above_another_one_belongs_to_neither(
    there: AtPoint, disabled: list[AtPoint]
) -> None:
    found = covered(there, disabled)

    assert found.window is None
    assert disabled[-1].name in found.name and there.name in found.name
