"""Uses the whole GUI on the real PC. Run on Windows, with your hands off the mouse and keyboard:

    uv run pytest tests/test_real_gui.py -m "real_pointer or real_keyboard or real_screen"

The GUI runs in a process of its own, as it does for a user, because focus and what is in front
only mean something between programs. Each test runs this file as a program that opens the GUI
and uses it, and has a window of its own for the Actions to be carried out on.

Nothing is ever pressed or typed in a window that these tests did not open, whatever goes wrong:
see `OwnMouse` and `OwnKeyboard`.
"""

import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Future
from ctypes import wintypes
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

import pytest
from PIL import Image
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractScrollArea,
    QApplication,
    QComboBox,
    QDialog,
    QLabel,
    QListWidget,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTreeWidget,
    QWidget,
)

from ghostcrawler import (
    Action,
    Area,
    ClickAction,
    FakeScreen,
    HoldAction,
    MouseBackend,
    MoveAction,
    Point,
    ShownWindow,
    TypeAction,
    capture,
    perform,
    perform_all,
    release,
)
from ghostcrawler.action_file import read_actions
from ghostcrawler.backend import StopCheck, real_mouse
from ghostcrawler.cli import main
from ghostcrawler.gui import bench_view, window as gui_window
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.countdown import Countdown
from ghostcrawler.gui.shared import numbered_monitors
from ghostcrawler.keyboard import KeyboardBackend, Window, real_keyboard
from ghostcrawler.screen import Screen, real_screen
from ghostcrawler.settings import Button
from test_real_keyboard import CLICK, TextBox, press_escape, push_the_mouse, watch

if TYPE_CHECKING:
    import tkinter

T = TypeVar("T")

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs a real Windows PC")

LIMIT_S = 150
"""How long the GUI may take for one test before it is ended."""
TEXT = "Héllo from the GUI "
MAGENTA, BLACK, GREEN = "#ff00ff", "#000000", "#00a000"
SQUARE_PX = 61
"""The width of a black square with a single magenta pixel in its middle."""

if sys.platform == "win32":
    # A private handle, so these signatures do not affect other users of ctypes.windll.
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    user32.SystemParametersInfoW.argtypes = [
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
        wintypes.UINT,
    ]
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short

NO_SIZE, NO_MOVE, NO_ORDER, NO_ACTIVATE = 0x1, 0x2, 0x4, 0x10
TOPMOST, NOT_TOPMOST = -1, -2
MAXIMISE, RESTORE = 3, 9
WM_CLOSE, WM_COMMAND, IDCANCEL = 0x10, 0x111, 2
EXTENDED_STYLE, TOOL_WINDOW, ROOT = -20, 0x80, 2


def area_of(window: int) -> Area:
    rect = wintypes.RECT()
    assert user32.GetWindowRect(window, ctypes.byref(rect))
    return Area(rect.left, rect.top, rect.right, rect.bottom)


def move_window(window: int, to: Point) -> None:
    flags = NO_SIZE | NO_ORDER | NO_ACTIVATE
    assert user32.SetWindowPos(window, None, to.x, to.y, 0, 0, flags)


def put_on_top(window: int) -> None:
    """In front of every ordinary window, which Windows allows in two steps, but not to stay."""
    for order in (TOPMOST, NOT_TOPMOST):
        user32.SetWindowPos(window, order, 0, 0, 0, 0, NO_SIZE | NO_MOVE | NO_ACTIVATE)


def in_front() -> int:
    return user32.GetForegroundWindow() or 0


def process_of(window: int) -> int:
    process = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(process))
    return process.value


def pressed_buttons() -> list[Button]:
    keys: dict[Button, int] = {"left": 1, "right": 2}
    return [button for button, key in keys.items() if user32.GetAsyncKeyState(key) < 0]


class OwnMouse:
    """The real mouse, which refuses to press anything but a window of these processes."""

    def __init__(self, processes: Sequence[int]) -> None:
        self._mouse = real_mouse()
        self._processes = processes

    def press(self, button: Button) -> None:
        at = self.position()
        window = user32.WindowFromPoint(wintypes.POINT(at.x, at.y))
        if not window or process_of(window) not in self._processes:
            raise OSError(f"Another program's window is at {at}, so nothing is pressed there")
        self._mouse.press(button)

    def release(self, button: Button) -> None:
        self._mouse.release(button)

    def monitors(self) -> Sequence[Area]:
        return self._mouse.monitors()

    def position(self) -> Point:
        return self._mouse.position()

    def move_to(self, target: Point) -> None:
        self._mouse.move_to(target)

    def wait(self, seconds: float, check: StopCheck) -> None:
        self._mouse.wait(seconds, check)

    def escape_pressed(self) -> bool:
        return self._mouse.escape_pressed()


class OwnKeyboard:
    """The real keyboard, which refuses to type into any window but one of these processes."""

    def __init__(self, processes: Sequence[int]) -> None:
        self._keyboard = real_keyboard()
        self._processes = processes

    def type_character(self, character: str) -> None:
        self.require_own_window()
        self._keyboard.type_character(character)

    def press_chord(self, keys: tuple[str, ...]) -> None:
        self.require_own_window()
        self._keyboard.press_chord(keys)

    def front_window(self) -> Window | None:
        return self._keyboard.front_window()

    def require_own_window(self) -> None:
        if process_of(in_front()) not in self._processes:
            raise OSError("Another program's window is in front, so nothing is typed")


# What runs in the process of the GUI.


class MainThread(QObject):
    """Does things in Qt's thread for another one, which must never have a widget itself."""

    _asked = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._asked.connect(lambda act: act(), Qt.ConnectionType.QueuedConnection)

    def post(self, act: Callable[[], None]) -> None:
        """Do it without waiting, such as for what opens a dialog and returns only after it."""
        self._asked.emit(act)

    def __call__(self, act: Callable[[], T]) -> T:
        done: Future[T] = Future()

        def call() -> None:
            try:
                done.set_result(act())
            except BaseException:
                # Without the exception itself, whose traceback can have widgets.
                done.set_exception(AssertionError(traceback.format_exc()))

        self._asked.emit(call)
        return done.result(timeout=15)


class RecordingScreen:
    """The real screen, which keeps the last picture of each monitor in memory."""

    def __init__(self) -> None:
        self._screen = real_screen()
        self.pictures: dict[Area, Image.Image] = {}

    def monitors(self) -> Sequence[Area]:
        return self._screen.monitors()

    def grab(self, area: Area) -> Image.Image:
        self.pictures[area] = self._screen.grab(area)
        return self.pictures[area]

    def windows(self) -> Sequence[ShownWindow]:
        return self._screen.windows()


class User:
    """Uses the open GUI as a person does, from another thread than Qt's."""

    def __init__(self, main_thread: MainThread, mouse: OwnMouse, keyboard: OwnKeyboard) -> None:
        self.main_thread = main_thread
        self.mouse = mouse
        self.keyboard = keyboard

    def wait_for(self, happened: Callable[[], T], what: str, timeout_s: float = 10) -> T:
        deadline = time.perf_counter() + timeout_s
        while not (result := happened()):
            if time.perf_counter() > deadline:
                raise AssertionError(f"This never happened: {what}. The GUI says: {self.words()}")
            time.sleep(0.01)
        return result

    # Looking

    def words(self) -> list[str]:
        """Every label that shows."""
        return self.main_thread(lambda: [each.text() for each in _showing(QLabel)])

    def ended(self) -> str:
        """How the last run or Bench ended, or nothing while it goes on."""
        ends = ("Finished", "Failed", "Stopped", "Cancelled", "Could not", "Passed")
        words = "\n".join(self.words()).splitlines()
        busy = any(line.startswith("Cannot start while") for line in words)
        return "" if busy else next((line for line in words if line.startswith(ends)), "")

    def column(self, number: int) -> list[str]:
        def read() -> list[str]:
            [tree] = [e for e in _showing(QTreeWidget) if e.accessibleName() == "List of Actions"]
            rows = [tree.topLevelItem(row) for row in range(tree.topLevelItemCount())]
            return [row.text(number) for row in rows if row]

        return self.main_thread(read)

    def window(self, kind: type[QWidget] = QMainWindow) -> int:
        """Windows' own number for the window of that kind, or 0 if it does not show."""

        def find() -> int:
            windows = [each for each in _showing(kind) if each.isWindow()]
            return int(windows[0].winId()) if windows else 0

        return self.main_thread(find)

    def is_away(self) -> bool:
        return self.main_thread(lambda: _main_window().isMinimized())

    def comes_to_the_front(self) -> bool:
        """Whether the main window gets the focus by itself."""
        window = self.window()
        deadline = time.perf_counter() + 3
        while time.perf_counter() < deadline:
            if in_front() == window:
                return True
            time.sleep(0.02)
        return False

    # Using the mouse

    def go_to(self, to: Point) -> None:
        # In two steps, as a hand never arrives in one jump. Qt can miss a single one onto a window
        # that has just moved to another monitor, and then shows nothing until the next.
        for x in (to.x + 1, to.x):
            result = perform(MoveAction(x=x, y=to.y, duration_s=0), self.mouse)
            assert result.ok, result.error
            time.sleep(0.05)  # Until Qt has noticed.

    def click_at(self, to: Point) -> None:
        result = perform(ClickAction(x=to.x, y=to.y, duration_s=0), self.mouse)
        assert result.ok, result.error

    def place_of(self, name: str) -> Point:
        """The physical pixel in the middle of a control."""

        def find() -> Point:
            control = _control(name)
            assert control.isEnabled(), f"{name} is disabled"
            parent = control.parentWidget()
            while parent:
                if isinstance(parent, QScrollArea):
                    parent.ensureWidgetVisible(control)
                parent = parent.parentWidget()
            window = control.window()
            scale = window.devicePixelRatioF()
            corner = wintypes.POINT(0, 0)
            assert user32.ClientToScreen(int(window.winId()), ctypes.byref(corner))
            seen = control.visibleRegion().boundingRect()
            assert not seen.isEmpty(), f"{name} cannot be seen"
            middle = control.mapTo(window, seen.center())
            return Point(corner.x + int(middle.x() * scale), corner.y + int(middle.y() * scale))

        return self.main_thread(find)

    def click(self, name: str) -> None:
        self.click_at(self.place_of(name))

    def show_in_front(self, corner: Point) -> None:
        """Move the main window there and click an empty part of it, so that it has the focus."""
        window = self.window()
        move_window(window, corner)
        put_on_top(window)
        time.sleep(0.3)  # Until it has the scaling of that monitor.
        self.click("Views")
        assert self.comes_to_the_front(), "The GUI did not get the focus after a click"

    # Actions

    def load(self, *actions: Action) -> None:
        def load() -> None:
            [view] = _main_window().findChildren(ActionsView)
            view._actions.load(actions)

        self.main_thread(load)

    def add(self, kind: str) -> None:
        def add() -> None:
            button = _control("Add")
            assert isinstance(button, QPushButton)
            [action] = [each for each in button.menu().actions() if each.text() == kind]
            action.trigger()

        self.main_thread(add)
        time.sleep(0.2)  # Until the form has a layout.

    def run(self, countdown_s: int) -> None:
        """Press the button, and return once the GUI is out of the way."""

        def set_countdown() -> None:
            countdown = _control("Countdown")
            assert isinstance(countdown, QSpinBox)
            countdown.setValue(countdown_s)

        self.main_thread(set_countdown)
        self.click("Run all")
        self.wait_for(self.is_away, "the window was minimised")

    def wait_for_end(self) -> str:
        return self.wait_for(self.ended, "the end", timeout_s=40)

    # Picking a point

    def open_picker(self) -> int:
        self.main_thread.post(lambda: _click("Pick a point"))
        picker = self.wait_for(lambda: self.window(QDialog), "the point picker opened")
        time.sleep(0.5)  # Until it is maximised and has a layout.
        return picker

    def choose_monitor(self, area: Area) -> None:
        def choose() -> None:
            for choice in _showing(QComboBox):
                rows = [n for n in range(choice.count()) if f": {area}" in choice.itemText(n)]
                if rows:
                    choice.setCurrentIndex(rows[0])
                    choice.activated.emit(rows[0])  # As if the user chose it.
                    return
            raise AssertionError(f"There is no choice of {area}")

        self.main_thread(choose)
        time.sleep(0.3)

    def zoom_to(self, zoom: int) -> None:
        self.main_thread(lambda: _click("100%"))
        for _ in range({1: 0, 8: 5}[zoom]):
            self.main_thread(lambda: _click("Zoom in"))
        assert f"{zoom * 100}%" in self.words()

    def under_the_pointer(self) -> Point | None:
        [words] = [each for each in self.words() if each.startswith("Under the pointer: ")]
        numbers = re.findall(r"-?\d+", words)
        return Point(int(numbers[0]), int(numbers[1])) if numbers else None

    def point_at(self, target: Point, shown: Area, zoom: int) -> None:
        """Scroll there, and move the pointer until the window says that it is on the target."""

        def scroll() -> None:
            canvas = _control("Image")
            assert isinstance(canvas, QAbstractScrollArea)
            for bar, at in (
                (canvas.horizontalScrollBar(), target.x - shown.left),
                (canvas.verticalScrollBar(), target.y - shown.top),
            ):
                bar.setValue(at * zoom - bar.pageStep() // 2)

        self.main_thread(scroll)
        middle = self.place_of("Image")
        self.go_to(middle)
        there = self.under_the_pointer()
        assert there, "The middle of the canvas shows no pixel"
        to = Point(middle.x + (target.x - there.x) * zoom, middle.y + (target.y - there.y) * zoom)
        self.go_to(to)
        there = self.under_the_pointer()
        assert there == target, f"{to} is said to show {there} and not {target}"

    def look_at_spot(self, target: Point, shown: Area, zoom: int) -> dict[str, Any]:
        """Compare what the screen really shows with what the picker says is there."""
        self.point_at(target, shown, zoom)
        pointer = self.mouse.position()
        seen = _magenta_near(pointer, reach=zoom * (SQUARE_PX // 2 - 5))
        if seen is None:
            return {"size": None}
        said: dict[str, list[int] | None] = {}
        for name, at in {
            "first": Point(seen.left, seen.top),
            "last": Point(seen.right - 1, seen.bottom - 1),
            "before": Point(seen.left - 1, seen.top - 1),
            "after": Point(seen.right, seen.bottom),
        }.items():
            self.go_to(at)
            under = self.under_the_pointer()
            said[name] = [under.x - target.x, under.y - target.y] if under else None
        self.go_to(Point(seen.right - 1, seen.top))
        return {"size": [seen.width, seen.height], **said}

    # Windows' own dialogs

    def wait_for_chooser(self, other_than: int = 0) -> int:
        def find() -> int:
            window = in_front()
            name = ctypes.create_unicode_buffer(100)
            user32.GetClassNameW(window, name, len(name))
            own = process_of(window) == os.getpid() and name.value == "#32770"
            return window if own and window != other_than else 0

        chooser = self.wait_for(find, "Windows' own dialog opened")
        time.sleep(0.7)  # Until it takes keys.
        return chooser

    def enter_keys(self, text: str) -> None:
        result = perform(
            TypeAction(text=text, words_per_minute=600), self.mouse, keyboard=self.keyboard
        )
        assert result.ok, result.error

    def escape(self) -> None:
        self.keyboard.require_own_window()
        press_escape()

    def close_everything(self) -> None:
        """Whatever is open and however far it got. The GUI then ends."""
        for _ in range(5):  # One of Windows' own dialogs may have opened another.
            window = in_front()
            name = ctypes.create_unicode_buffer(100)
            user32.GetClassNameW(window, name, len(name))
            if process_of(window) != os.getpid() or name.value != "#32770":
                break
            # As if Cancel was pressed, because a question may ignore being closed.
            user32.PostMessageW(window, WM_COMMAND, IDCANCEL, 0)
            user32.PostMessageW(window, WM_CLOSE, 0, 0)
            time.sleep(0.3)
        # Unlike quit(), it does not close the windows first, which could ask something.
        self.main_thread.post(lambda: QApplication.exit(0))


W = TypeVar("W", bound=QWidget)


def _showing(kind: type[W]) -> list[W]:
    """Those that show, of every window. In the main thread only, like the next ones."""
    found: list[W] = []
    for window in QApplication.topLevelWidgets():
        if isinstance(window, kind) and window.isVisible():
            found.append(window)
        found += [each for each in window.findChildren(kind) if each.isVisible()]
    return list(dict.fromkeys(found))  # A dialog is also a child of the main window.


def _main_window() -> QMainWindow:
    [window] = _showing(QMainWindow)
    return window


def _control(name: str) -> QWidget:
    """The control that shows with that text or accessible name."""
    [found] = [
        each
        for each in _showing(QWidget)
        if name == each.accessibleName()
        or (isinstance(each, QAbstractButton) and name == each.text().replace("&", ""))
    ]
    return found


def _click(name: str) -> None:
    button = _control(name)
    assert isinstance(button, QAbstractButton) and button.isEnabled(), f"{name} is disabled"
    button.click()


def _switch_to(view: str) -> None:
    sidebar = _control("Views")
    assert isinstance(sidebar, QListWidget)
    [item] = sidebar.findItems(view, Qt.MatchFlag.MatchExactly)
    sidebar.setCurrentItem(item)


def _magenta_near(pointer: Point, reach: int) -> Area | None:
    """Where the spot's pixel is on the real screen, which has no pointer in its pictures."""
    monitors = numbered_monitors(real_screen())
    [number] = [number for number, area in monitors.items() if pointer in area]
    picture = capture(number)
    corner = picture.area.nearest(Point(pointer.x - reach, pointer.y - reach))
    end = picture.area.nearest(Point(pointer.x + reach, pointer.y + reach))
    x, y = corner.x - picture.area.left, corner.y - picture.area.top
    part = picture.image.convert("RGB").crop((x, y, x + end.x - corner.x, y + end.y - corner.y))
    # Not compared exactly, because HDR and colour profiles can change colours a little. Nothing
    # else near the spot is bright.
    box = part.getchannel("R").point(lambda level: 255 if level > 127 else 0).getbbox()
    if box is None:
        return None
    return Area(corner.x + box[0], corner.y + box[1], corner.x + box[2], corner.y + box[3])


def pick_type_save_and_run(user: User, x: int, y: int, file: str) -> dict[str, Any]:
    target = Point(x, y)
    screen = next(area for area in user.mouse.monitors() if target in area)
    found: dict[str, Any] = {}
    # In front of the text box, which the picker and the run then have to see behind it.
    user.show_in_front(Point(screen.left + 20, screen.top + 20))
    user.add("Click")
    user.click("Pick a point")
    user.wait_for(lambda: user.window(QDialog), "the point picker opened")
    time.sleep(0.5)
    user.click("100%")
    user.point_at(target, screen, zoom=1)
    user.click_at(user.mouse.position())
    user.wait_for(lambda: user.column(1) == [f"Click {target}"], f"{target} was picked")
    user.add("Type")

    def enter() -> None:
        text = _control("Text")
        assert isinstance(text, QPlainTextEdit)
        text.setPlainText(TEXT)

    user.main_thread(enter)
    found["lines"] = user.column(1)

    user.click("Save as...")
    user.wait_for_chooser()
    user.enter_keys(f"{file}\n")
    user.wait_for(Path(file).exists, "the Action file was saved")
    user.wait_for(user.comes_to_the_front, "the chooser closed")

    found["runs"] = []
    for countdown_s in (0, 1):
        user.run(countdown_s)
        end = user.wait_for_end()
        found["runs"].append([end, user.comes_to_the_front()])
    return found


def count_down(user: User, box: int) -> dict[str, Any]:
    [primary] = [area for area in user.mouse.monitors() if Point(0, 0) in area]
    user.show_in_front(Point(primary.left + 20, primary.top + 20))
    middle = Point(primary.left + primary.width // 2, primary.top + primary.height // 2)
    user.load(MoveAction(x=middle.x, y=middle.y, duration_s=0.5))
    user.run(4)
    counting = user.wait_for(lambda: user.window(Countdown), "the countdown showed")
    main_window = user.window()
    took_it_at_first = in_front() in (counting, main_window)
    place = area_of(counting)
    # The text box goes behind it, and a click on the countdown should reach the box.
    move_window(box, Point(place.left - 100, place.top - 50))
    put_on_top(box)
    user.click_at(Point(place.left + place.width // 2, place.top + place.height // 2))
    user.wait_for(lambda: in_front() == box, "the click went through the countdown", 2)
    fronts = {box}
    while user.is_away():
        front = in_front()
        if user.is_away():  # Still, so the main window has no business in front.
            fronts.add(front)
        time.sleep(0.005)
    end = user.wait_for_end()
    return {
        "took the focus": took_it_at_first or bool(fronts - {box, 0}),
        "off centre": abs((place.left + place.right) - (primary.left + primary.right)) / 2,
        "from the top": place.top - primary.top,
        "end": end,
        "back in front": user.comes_to_the_front(),
    }


def stop_in_every_way(user: User, x: int, y: int) -> list[dict[str, Any]]:
    click = ClickAction(x=x, y=y, duration_s=0)
    user.load(click, HoldAction(hold_s=30), click)
    found = []
    [primary] = [area for area in user.mouse.monitors() if Point(0, 0) in area]
    user.show_in_front(Point(primary.left + 20, primary.top + 20))
    for way in ("Esc", "mouse", "Esc during the countdown"):
        during_countdown = way == "Esc during the countdown"
        user.run(30 if during_countdown else 0)
        if during_countdown:
            user.click_at(Point(x, y))  # So that Esc goes to the text box.
            time.sleep(0.2)
        else:
            user.wait_for(lambda: user.column(2)[0].startswith("Done"), "the Click was done")
            user.wait_for(lambda: pressed_buttons() == ["left"], "the Hold began")
        if way == "mouse":
            push_the_mouse()
        else:
            user.escape()
        end = user.wait_for_end()
        found.append(
            {
                "end": end,
                "results": [result.split(" in ")[0] for result in user.column(2)],
                "pressed": pressed_buttons(),
                "back in front": user.comes_to_the_front(),
            }
        )
    return found


def close_during_a_hold(user: User, x: int, y: int) -> dict[str, Any]:
    user.load(ClickAction(x=x, y=y, duration_s=0), HoldAction(hold_s=30))
    [primary] = [area for area in user.mouse.monitors() if Point(0, 0) in area]
    user.show_in_front(Point(primary.left + 20, primary.top + 20))
    user.run(0)
    user.wait_for(lambda: user.column(2)[0].startswith("Done"), "the Click was done")
    user.wait_for(lambda: pressed_buttons() == ["left"], "the Hold began")
    window = user.window()
    began = time.perf_counter()
    user32.PostMessageW(window, WM_CLOSE, 0, 0)  # What the taskbar's Close window sends.
    while user32.IsWindowVisible(window) and time.perf_counter() - began < 5:
        time.sleep(0.01)
    return {"closed": not user32.IsWindowVisible(window), "pressed": pressed_buttons()}


def pick_the_spots(
    user: User, spots: list[list[int]], windows: list[int]
) -> list[dict[str, Any]]:
    """On each monitor: pick what is on it, then move the picker to the next one and pick there.

    windows are those that show the spots.
    """

    def choose_monitor(area: Area) -> None:
        # While the GUI hides, Windows may bring any other program to the front, over a spot.
        for window in windows:
            user32.SetWindowPos(window, TOPMOST, 0, 0, 0, 0, NO_SIZE | NO_MOVE | NO_ACTIVATE)
        user.choose_monitor(area)
        for window in windows:
            user32.SetWindowPos(window, NOT_TOPMOST, 0, 0, 0, 0, NO_SIZE | NO_MOVE | NO_ACTIVATE)
        put_on_top(picker)
        time.sleep(0.2)

    points = [Point(x, y) for x, y in spots]
    shown_on = {point: area for point in points for area in user.mouse.monitors() if point in area}
    found = []
    user.add("Click")
    for number, first in enumerate(points):
        second = points[(number + 1) % len(points)]
        user.show_in_front(Point(shown_on[first].left + 60, shown_on[first].top + 60))
        picker = user.open_picker()
        choose_monitor(shown_on[first])
        for zoom in (1, 8):
            user.zoom_to(zoom)
            found.append(user.look_at_spot(first, shown_on[first], zoom))
        # As Windows key, Shift and an arrow do it.
        user32.ShowWindow(picker, RESTORE)
        move_window(picker, Point(shown_on[second].left + 40, shown_on[second].top + 40))
        user32.ShowWindow(picker, MAXIMISE)
        time.sleep(0.7)
        choose_monitor(shown_on[second])
        for zoom in (1, 8):
            user.zoom_to(zoom)
            found.append(user.look_at_spot(second, shown_on[second], zoom))
        clicked = user.mouse.position()
        user.click_at(clicked)
        user.wait_for(lambda: not user.window(QDialog), "the point picker closed")
        # Reported and not checked here, so that a failure also shows what was seen before it.
        found.append({"clicked": [clicked.x, clicked.y], "picked": user.column(1)})
    return found


def take_screenshots(user: User, backdrops: list[int]) -> list[dict[str, Any]]:
    """With the main window and then the point picker on each monitor, before a backdrop."""
    recording = RECORDING[0]
    found = []

    def look(what: str, window: int, area: Area, take: Callable[[], None]) -> None:
        for _ in range(4):
            # Not to stay on top, because they would then cover a GUI that is not gone yet.
            for each in (*backdrops, user.window(), window):
                put_on_top(each)
            time.sleep(0.4)
            covered = area_of(window)
            with_it = recording.grab(area)
            take()
            without = recording.pictures[area]
            assert without is not with_it, "No screenshot was taken"
            # As this screen shows its colour. The corner never has the GUI, but while that hides,
            # Windows may bring another program to the front. Then this shows nothing either way.
            backdrop = without.convert("RGB").getpixel((2, 2))
            assert isinstance(backdrop, tuple)
            if backdrop[1] > 100 and backdrop[0] < 90:
                break
        else:
            raise AssertionError(f"Another program keeps covering the backdrop on {area}")
        found.append(
            {
                "what": f"{what} on {area}",
                "before": _differences(with_it, area, covered, backdrop),
                "after": _differences(without, area, covered, backdrop),
            }
        )

    for area in recording.monitors():
        user.main_thread(lambda: _switch_to("Screenshot"))
        move_window(user.window(), Point(area.left + 60, area.top + 60))
        time.sleep(0.4)
        user.choose_monitor(area)
        take = "Take screenshot"
        look(
            "the main window",
            user.window(),
            area,
            lambda: user.main_thread(lambda: _click(take)),
        )
        user.main_thread(lambda: _switch_to("Actions"))
        user.load(ClickAction())
        put_on_top(user.window())
        picker = user.open_picker()
        others = [other for other in recording.monitors() if other != area]
        for other in others[:1]:
            user.choose_monitor(other)
        look("the point picker", picker, area, lambda: user.choose_monitor(area))
        user.main_thread(lambda: _click("Cancel"))
        user.wait_for(lambda: not user.window(QDialog), "the point picker closed")
    return found


def _differences(
    picture: Image.Image, area: Area, covered: Area, backdrop: tuple[int, ...]
) -> int:
    """How many pixels do not have the backdrop's colour, where the window was."""
    edge = 60  # Room for its shadow, and none for the taskbar.
    left, top = max(covered.left - edge, area.left), max(covered.top - edge, area.top)
    right, bottom = min(covered.right + edge, area.right), min(covered.bottom, area.bottom - 150)
    part = picture.convert("RGB").crop(
        (left - area.left, top - area.top, right - area.left, bottom - area.top)
    )
    wrong = Image.new("L", part.size)
    for channel, level in zip(part.split(), backdrop, strict=True):
        off = channel.point([255 if abs(each - level) > 3 else 0 for each in range(256)])
        wrong.paste(255, mask=off)
    return wrong.histogram()[255]


def use_the_choosers(user: User, folder: str) -> dict[str, Any]:
    """With pictures that are made up, so that nothing of the desktop is saved."""
    file, picture = Path(folder, "list.yaml"), Path(folder, "picture.png")
    found: dict[str, Any] = {}
    [primary] = [area for area in user.mouse.monitors() if Point(0, 0) in area]
    user.show_in_front(Point(primary.left + 60, primary.top + 60))

    def save(name: str, button: str = "Save as...") -> None:
        user.click(button)
        user.wait_for_chooser()
        user.enter_keys(f"{Path(folder, name)}\n")

    def replace(button: str, yes: bool) -> None:
        user.click(button)
        chooser = user.wait_for_chooser()
        user.enter_keys(f"{file if button == 'Save as...' else picture}\n")
        user.wait_for_chooser(other_than=chooser)  # The question. No is chosen at first.
        user.enter_keys("\t\n" if yes else "\n")
        if not yes:
            user.wait_for(lambda: in_front() == chooser, "the question closed")
            time.sleep(0.3)
            user.escape()
        assert user.comes_to_the_front(), "The chooser did not close"

    user.load(MoveAction(x=1, y=2))
    save("list")
    user.wait_for(file.exists, "the file was saved with the ending .yaml")
    assert user.comes_to_the_front()
    user.load(MoveAction(x=3, y=4))
    replace("Save as...", yes=False)
    found["after No"] = file.read_text()
    before = file.stat().st_mtime_ns
    replace("Save as...", yes=True)
    user.wait_for(lambda: file.stat().st_mtime_ns != before, "the file was replaced")
    found["after Yes"] = file.read_text()
    user.load(ClickAction())
    user.click("Open...")
    user.wait_for_chooser()
    user.enter_keys(f"{file}\n")
    user.wait_for(lambda: user.column(1) == ["Move (3, 4)"], "the file was opened")

    user.main_thread(lambda: _switch_to("Screenshot"))
    user.main_thread(lambda: _click("Take screenshot"))
    assert user.comes_to_the_front()
    save("picture", "Save…")
    user.wait_for(picture.exists, "the picture was saved with the ending .png")
    assert user.comes_to_the_front()
    before = picture.stat().st_mtime_ns
    replace("Save…", yes=False)
    found["picture kept"] = picture.stat().st_mtime_ns == before
    replace("Save…", yes=True)
    user.wait_for(lambda: picture.stat().st_mtime_ns > before, "the picture was replaced")
    return found


def cancel_the_bench(user: User, x: int, y: int, during: str) -> dict[str, Any]:
    [primary] = [area for area in user.mouse.monitors() if Point(0, 0) in area]
    # Beside the text box, which must stay in sight.
    move_window(user.window(), Point(primary.left + 720, primary.top + 60))
    user.main_thread(lambda: _switch_to("Bench"))
    user.main_thread(lambda: _click("Start the Bench"))
    if during == "a Hold":
        user.wait_for(lambda: pressed_buttons() == ["left"], "the Hold began", 20)
    else:
        words = "Press Start on the page"
        user.wait_for(lambda: words in " ".join(user.words()), "it asked to press Start", 20)
    user.main_thread(lambda: _click("Cancel"))
    return {"end": user.wait_for_end(), "pressed": pressed_buttons()}


SCENARIOS: dict[str, Callable[..., Any]] = {
    each.__name__: each
    for each in (
        pick_type_save_and_run,
        count_down,
        stop_in_every_way,
        close_during_a_hold,
        pick_the_spots,
        take_screenshots,
        use_the_choosers,
        cancel_the_bench,
    )
}
RECORDING: list[RecordingScreen] = []
"""The screen that `take_screenshots` looks through."""

NO_BROWSER = "import webbrowser; webbrowser.open = lambda url: True\n"
HOLDING = """
import sys
sys.path.insert(0, {tests!r})
import ghostcrawler.bench
from ghostcrawler import HoldAction, MoveAction, perform_all
from test_real_gui import OwnMouse

def run_bench(mouse, keyboard):
    print("Press Start", flush=True)
    actions = [MoveAction(x={x}, y={y}, duration_s=0), HoldAction(hold_s=30)]
    list(perform_all(actions, OwnMouse([{process}])))

ghostcrawler.bench.run_bench = run_bench
"""
"""In place of the checks, so that the button is down for long enough to cancel meanwhile."""


def use_gui(scenario: str, given: dict[str, Any], tests_process: int) -> dict[str, Any]:
    """Open the GUI, carry out a scenario on it and close it. Gives what that found."""
    processes = [os.getpid(), tests_process]
    mouse, keyboard = OwnMouse(processes), OwnKeyboard(processes)  # Before Qt, as `open_gui` does.
    screen: Screen = real_screen()
    if scenario == "take_screenshots":
        RECORDING.append(RecordingScreen())
        screen = RECORDING[0]
    elif scenario == "use_the_choosers":
        screen = FakeScreen(Image.new("RGB", (320, 200), "teal"))
    elif scenario == "cancel_the_bench":
        holding = HOLDING.format(
            tests=str(Path(__file__).parent), x=given["x"], y=given["y"], process=tests_process
        )
        code = (holding if given["during"] == "a Hold" else NO_BROWSER) + bench_view.BENCH
        setattr(gui_window, "BenchView", lambda shared: bench_view.BenchView(shared, code))

    app = QApplication([])
    user = User(MainThread(), mouse, keyboard)
    found: dict[str, Any] = {}

    def note(kind: Any, error: Any, trace: Any) -> None:
        found["problem"] = "".join(traceback.format_exception(kind, error, trace))

    sys.excepthook = note  # For what raises while Qt is calling it.

    def use() -> None:
        try:
            user.wait_for(user.window, "the main window opened")
            found["found"] = SCENARIOS[scenario](user, **given)
        except BaseException:
            found["problem"] = traceback.format_exc()
            print(found["problem"], flush=True)  # Now, in case the GUI cannot be closed.
        finally:
            user.close_everything()

    using = threading.Thread(target=use, daemon=True)
    QTimer.singleShot(0, using.start)
    found["code"] = gui_window.open_gui(mouse, screen, keyboard)
    using.join(20)
    del app
    return found


# What runs in the process of the tests.


@pytest.fixture(autouse=True)
def nothing_left_pressed() -> Iterator[None]:
    assert pressed_buttons() == [], "Take your hands off the mouse"
    before = real_mouse().position()
    yield
    left_pressed = pressed_buttons()
    for button in left_pressed:
        release(button)
    real_mouse().move_to(before)
    assert left_pressed == []


def use_in_own_process(scenario: Callable[..., Any], **given: Any) -> Any:
    """What the scenario found. The GUI has ended by then, whatever happened."""
    command = [sys.executable, __file__, scenario.__name__, json.dumps(given), str(os.getpid())]
    environment = {**os.environ, "QT_QPA_PLATFORM": "windows", "PYTHONIOENCODING": "utf-8"}
    with subprocess.Popen(
        command,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    ) as gui:
        try:
            output, _ = gui.communicate(timeout=LIMIT_S)
        except subprocess.TimeoutExpired:
            gui.kill()
            output, _ = gui.communicate()
        finally:
            gui.kill()  # Nothing, if it has ended.
    result = [line for line in output.splitlines() if line.startswith(FOUND)]
    assert result, f"The GUI ended with {gui.returncode} without a result:\n{output}"
    found = json.loads(result[-1].removeprefix(FOUND))
    assert "problem" not in found, found["problem"]
    assert "found" in found, f"The GUI was closed before the test was done:\n{output}"
    assert gui.returncode == 0, output
    return found["found"]


FOUND = "Found: "


@pytest.fixture
def box() -> Iterator[TextBox]:
    """In front of every ordinary window, until another comes to the front."""
    real_mouse()  # Makes positions physical pixels, before the window is placed.
    box = TextBox("GhostCrawler GUI test")
    try:
        mouse = OwnMouse([os.getpid()])
        clicked = watch(lambda: perform(CLICK, mouse))
        if not clicked.ok or in_front() != box.window.value:
            pytest.skip("another window is in front of the test window")
        box.clear()
        put_on_top(box.window.value)
        yield box
    finally:
        box.close()


@pytest.mark.real_keyboard
def test_a_point_is_picked_in_a_text_box_and_text_typed_there_also_from_the_saved_file(
    box: TextBox, tmp_path: Path
) -> None:
    file = tmp_path / "from the gui.yaml"
    x, y = CLICK.x, CLICK.y
    assert x is not None and y is not None

    found = watch(
        lambda: use_in_own_process(
            pick_type_save_and_run, x=x, y=y, file=str(file)
        )
    )

    assert found["lines"] == [f"Click ({x}, {y})", f"Type {len(TEXT)} characters"]
    # With a countdown of 0 s and of 1 s, and the GUI in front again after each.
    assert found["runs"] == [["Finished", True], ["Finished", True]]
    assert box.text() == TEXT * 2
    assert read_actions(file.read_bytes()) == [ClickAction(x=x, y=y), TypeAction(text=TEXT)]

    box.clear()
    assert box.window.value
    put_on_top(box.window.value)
    own = [os.getpid()]
    mouse: MouseBackend = OwnMouse(own)
    keyboard: KeyboardBackend = OwnKeyboard(own)
    assert watch(lambda: main(["run", str(file)], mouse, None, keyboard)) == 0
    assert box.text() == TEXT


@pytest.mark.real_pointer
def test_the_countdown_never_takes_the_focus_and_lets_clicks_through(box: TextBox) -> None:
    found = watch(lambda: use_in_own_process(count_down, box=box.window.value))

    assert not found["took the focus"]
    assert found["off centre"] <= 3
    assert 0 < found["from the top"] < 200
    assert (found["end"], found["back in front"]) == ("Finished", True)


@pytest.mark.real_pointer
def test_esc_and_moving_the_mouse_stop_a_run_and_esc_cancels_the_countdown(box: TextBox) -> None:
    runs = watch(lambda: use_in_own_process(stop_in_every_way, x=CLICK.x, y=CLICK.y))

    esc, by_hand = "Esc was pressed", "the mouse was moved by hand"
    assert [run["end"] for run in runs] == [
        f"Stopped in Action 2: {esc}",
        f"Stopped in Action 2: {by_hand}",
        f"Cancelled: {esc}",
    ]
    assert [run["results"] for run in runs] == [
        ["Done", f"Stopped: {esc}", "Not reached"],
        ["Done", f"Stopped: {by_hand}", "Not reached"],
        ["Not reached"] * 3,
    ]
    assert [(run["pressed"], run["back in front"]) for run in runs] == [([], True)] * 3


@pytest.mark.real_pointer
def test_closing_the_gui_during_a_hold_leaves_no_button_pressed(box: TextBox) -> None:
    found = watch(lambda: use_in_own_process(close_during_a_hold, x=CLICK.x, y=CLICK.y))

    assert found == {"closed": True, "pressed": []}
    assert pressed_buttons() == []


@pytest.mark.real_pointer
@pytest.mark.parametrize("during", ["the wait for Start", "a Hold"])
def test_cancelling_the_bench_leaves_no_button_pressed(box: TextBox, during: str) -> None:
    """The real process of the Bench, but it opens no page in the browser, which could not be
    closed again from here."""
    found = watch(
        lambda: use_in_own_process(cancel_the_bench, x=CLICK.x, y=CLICK.y, during=during)
    )

    assert found == {"end": "Cancelled", "pressed": []}


@pytest.mark.real_keyboard
def test_windows_own_choosers_add_the_ending_and_ask_before_replacing(tmp_path: Path) -> None:
    found = use_in_own_process(use_the_choosers, folder=str(tmp_path))

    assert "x: 1" in found["after No"] and "x: 3" in found["after Yes"]
    assert found["picture kept"]
    with Image.open(tmp_path / "picture.png") as picture:
        assert picture.size == (320, 200)
    assert sorted(each.name for each in tmp_path.iterdir()) == ["list.yaml", "picture.png"]


@pytest.fixture(scope="module")
def toolkit() -> Iterator["tkinter.Tk"]:
    """Shared, because starting one for each test occasionally failed."""
    import tkinter  # Not every Python on Linux has it, and this only runs on Windows.

    real_mouse()  # Makes positions physical pixels, before any window is placed.
    tk = tkinter.Tk()
    tk.withdraw()
    yield tk
    tk.destroy()


def keep_drawing(tk: "tkinter.Tk", act: Callable[[], T]) -> T:
    """Do something in the background while the windows of the tests go on responding."""
    done: Future[T] = Future()

    def work() -> None:
        try:
            done.set_result(act())
        except BaseException as problem:
            done.set_exception(problem)

    working = threading.Thread(target=work)
    working.start()
    try:
        while not done.done():
            tk.update()
            time.sleep(0.005)
    finally:
        working.join()
    return done.result()


def coloured_window(tk: "tkinter.Tk", area: Area, colour: str) -> "tkinter.Toplevel":
    """A window with nothing but a colour, in front of every ordinary window."""
    import tkinter

    window = tkinter.Toplevel(tk, background=colour)
    window.overrideredirect(True)
    window.geometry(f"{area.width}x{area.height}+{area.left}+{area.top}")
    window.update()
    # Not a tool window, as Tk makes it. Windows passes over those when it brings the next window
    # to the front once the GUI hides, and another program's could then cover this one.
    frame = user32.GetAncestor(window.winfo_id(), ROOT)
    style = user32.GetWindowLongW(frame, EXTENDED_STYLE)
    user32.SetWindowLongW(frame, EXTENDED_STYLE, style & ~TOOL_WINDOW)
    for topmost in (True, False):
        window.attributes("-topmost", topmost)
        window.update()
    return window


@pytest.mark.real_pointer
def test_a_picked_point_is_exactly_what_is_seen_there_on_every_monitor(
    toolkit: "tkinter.Tk",
) -> None:
    import tkinter

    half = SQUARE_PX // 2
    points, windows, frames = [], [], []
    try:
        for area in real_mouse().monitors():
            # Odd places, away from the middle, where a wrong scale would show.
            at = Point(area.left + area.width * 3 // 10 + 1, area.top + area.height * 2 // 5 + 1)
            square = Area(at.x - half, at.y - half, at.x + half + 1, at.y + half + 1)
            window = coloured_window(toolkit, square, BLACK)
            windows.append(window)
            tkinter.Frame(window, background=MAGENTA).place(x=half, y=half, width=1, height=1)
            window.update()
            points.append([at.x, at.y])
            frames.append(user32.GetAncestor(window.winfo_id(), ROOT))

        looks = keep_drawing(
            toolkit,
            lambda: use_in_own_process(pick_the_spots, spots=points, windows=frames),
        )
    finally:
        for window in windows:
            window.destroy()

    exact = {"first": [0, 0], "last": [0, 0], "before": [-1, -1], "after": [1, 1]}
    picks = [look for look in looks if "picked" in look]
    seen = [look for look in looks if "picked" not in look]
    expected = [{"size": [zoom, zoom], **exact} for _ in points for zoom in (1, 8, 1, 8)]
    targets = [Point(x, y) for x, y in points[1:] + points[:1]]
    assert (seen, [pick["picked"] for pick in picks]) == (
        expected,
        [[f"Click {target}"] for target in targets],
    ), json.dumps(looks, indent=1)


@pytest.mark.real_screen
def test_the_gui_is_not_in_its_own_screenshots(toolkit: "tkinter.Tk") -> None:
    animations = wintypes.BOOL()
    user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(animations), 0)
    if not animations.value:
        pytest.skip("turn on animation effects in Windows, because those are what takes time")
    backdrops = []
    try:
        for area in real_mouse().monitors():
            backdrops.append(coloured_window(toolkit, area, GREEN))
        frames = [user32.GetAncestor(each.winfo_id(), ROOT) for each in backdrops]
        looks = keep_drawing(
            toolkit, lambda: use_in_own_process(take_screenshots, backdrops=frames)
        )
    finally:
        for backdrop in backdrops:
            backdrop.destroy()

    assert len(looks) == 2 * len(backdrops)
    # Seen when it is there, so that nothing seen means that it is gone.
    assert [look["what"] for look in looks if look["before"] < 10_000] == []
    assert {look["what"]: look["after"] for look in looks if look["after"]} == {}


if __name__ == "__main__":
    result = use_gui(sys.argv[1], json.loads(sys.argv[2]), int(sys.argv[3]))
    print(FOUND + json.dumps(result), flush=True)
