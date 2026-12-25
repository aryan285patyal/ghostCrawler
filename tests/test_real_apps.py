"""Switches between real windows, closes them, and opens real Apps. Run on Windows, with your hands
off the mouse and keyboard: uv run pytest -m real_apps

Only windows that these tests opened are ever used. Those to switch between have a title that no
other window has, and are each of a program of their own: this file. The Apps to open come with
Windows, and a test is skipped if its App is not there or is already open.
"""

import ctypes
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from ctypes import wintypes
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from ghostcrawler import (
    Action,
    App,
    AppWindow,
    ClickAction,
    CloseAction,
    OpenAction,
    Point,
    Profile,
    SwitchAction,
    TypeAction,
    WindowSize,
    perform_all,
)
from ghostcrawler.backend import real_mouse

pytestmark = [
    pytest.mark.real_apps,
    pytest.mark.skipif(sys.platform != "win32", reason="needs real Windows Apps"),
]

if sys.platform == "win32":
    from ghostcrawler.windows_apps import WindowsAppsBackend
    from ghostcrawler.windows_list import area_of
    from ghostcrawler.windows_of_apps import _program

    PYTHON = App("Python", id="python", location=_program(os.getpid()))
    """What the windows of these tests belong to. It need not be in the Start menu."""

    class OwnApps(WindowsAppsBackend):
        def apps(self) -> Sequence[App]:
            return [PYTHON]


OBJID_MENU = -3
CLICK = ClickAction(x=450, y=350, duration_s=0)
"""In the middle of every window of these tests, which are all in the same place."""


class OwnWindow:
    """A text box in a program of its own."""

    def __init__(self) -> None:
        self.title = f"GhostCrawler test {uuid4().hex}"
        self._program = subprocess.Popen(
            [sys.executable, __file__, self.title],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        assert self._ask("") == "\n"  # It is open once it answers.

    def switch(self) -> SwitchAction:
        return SwitchAction(app="Python", title=self.title)

    def text(self) -> str:
        return self._ask("text").removesuffix("\n")

    def move(self) -> None:
        """300 pixels to the right and 150 down."""
        self._ask("move")

    def clicked(self) -> str:
        """Where in the text box the last click was, as the window itself was told."""
        return self._ask("clicked").removesuffix("\n")

    def minimise(self) -> None:
        self._ask("minimise")

    def cover(self, what: str) -> None:
        """Have something of this program in the middle and above everything: its "dialog",
        "another" window, or the window "itself"."""
        self._ask(what)

    def menu(self) -> Point:
        """The middle of the one menu in its menu bar."""
        x, y = self._ask("menu").split()
        return Point(int(x), int(y))

    def ask_before_closing(self) -> None:
        """Have it ask a question once it is asked to close, which nothing here answers."""
        self._ask("question")

    def _ask(self, what: str) -> str:
        assert self._program.stdin and self._program.stdout
        self._program.stdin.write(f"{what}\n")
        self._program.stdin.flush()
        return self._program.stdout.readline()

    def close(self) -> None:
        self._program.kill()
        self._program.communicate()


@pytest.fixture
def windows() -> Iterator[tuple[OwnWindow, OwnWindow]]:
    """Two, of which the second covers the first."""
    real_mouse()  # Makes positions physical pixels.
    opened: list[OwnWindow] = []
    try:
        opened.append(OwnWindow())
        opened.append(OwnWindow())
        yield opened[0], opened[1]
    finally:
        for each in opened:
            each.close()


def own(window: OwnWindow, apps: "OwnApps") -> AppWindow:
    [found] = [each for each in apps.windows(PYTHON) if each.title == window.title]
    return found


@pytest.mark.parametrize("minimised", [False, True])
def test_a_click_and_typing_go_to_the_window_switched_to(
    windows: tuple[OwnWindow, OwnWindow], minimised: bool
) -> None:
    first, second = windows
    if minimised:
        first.minimise()
    actions: list[Action] = [
        first.switch(),
        CLICK,
        TypeAction(text="one", words_per_minute=600),
        second.switch(),
        CLICK,
        TypeAction(text="two", words_per_minute=600),
    ]

    results = list(perform_all(actions, apps=OwnApps()))

    assert [result.error for result in results] == [None] * len(actions)
    assert (first.text(), second.text()) == ("one", "two")


def test_the_window_is_brought_back_between_two_actions(
    windows: tuple[OwnWindow, OwnWindow],
) -> None:
    first, second = windows
    apps = OwnApps()
    actions: list[Action] = [first.switch(), CLICK, TypeAction(text="one", words_per_minute=600)]

    for result in perform_all(actions, apps=apps):
        assert result.ok, result.error
        apps.bring_to_front(own(second, apps))

    assert (first.text(), second.text()) == ("one", "")


def test_nothing_is_typed_once_the_window_has_gone(
    windows: tuple[OwnWindow, OwnWindow],
) -> None:
    first, second = windows
    results = perform_all([first.switch(), TypeAction(text="secret")], apps=OwnApps())
    assert next(results).ok
    first.close()

    failed = next(results)

    assert "is not there any more" in (failed.error or "")
    assert second.text() == ""


CHARACTER_MAP = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\charmap.exe"
CALCULATOR = "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"
NOTEPAD = "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"
CLOCK = "Microsoft.WindowsAlarms_8wekyb3d8bbwe!App"
WM_CLOSE = 0x10


@pytest.fixture
def closing() -> Iterator[list[App]]:
    """Closes every window of the Apps that a test puts in here, none of which was open before."""
    opened: list[App] = []
    yield opened
    if sys.platform == "win32":
        apps = WindowsAppsBackend()
        for app in opened:
            deadline = time.perf_counter() + 5
            while left := apps.windows(app):
                for window in left:
                    ctypes.windll.user32.PostMessageW(window.id, WM_CLOSE, 0, 0)
                assert time.perf_counter() < deadline, "A window of the test is still open"
                time.sleep(0.2)


def not_open_yet(app_id: str, closing: list[App]) -> App:
    apps = WindowsAppsBackend()
    app = next((each for each in apps.apps() if each.id == app_id), None)
    if app is None:
        pytest.skip("the App is not on this PC")
    if apps.windows(app):
        pytest.skip("the App is already open")
    closing.append(app)
    return app


@pytest.mark.parametrize("app_id", [CHARACTER_MAP, CALCULATOR])
def test_an_app_opens_in_a_new_window_each_time(app_id: str, closing: list[App]) -> None:
    app = not_open_yet(app_id, closing)
    apps = WindowsAppsBackend()
    in_front = []

    for result in perform_all([OpenAction(app=app.location)] * 2, apps=apps):
        assert (result.error, result.note) == (None, None)
        front = apps.front_window()
        assert front
        in_front.append(front.id)

    assert len(set(in_front)) == 2
    assert {window.id for window in apps.windows(app)} == set(in_front)


def test_an_app_that_allows_one_window_gives_it_again(closing: list[App]) -> None:
    app = not_open_yet(CLOCK, closing)

    first, second = perform_all([OpenAction(app=app.location)] * 2, apps=WindowsAppsBackend())

    assert (first.error, first.note) == (None, None)
    assert second.ok and second.note


@pytest.fixture
def own_browsers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[str], tuple[App, "WindowsAppsBackend"]]]:
    """Gives a browser with two new, empty profiles of its own, in a temporary folder.

    Never the user's: neither theirs, nor any window of them, is looked at or changed.
    """
    started: list[Any] = []
    really_start = subprocess.Popen

    def start(command: list[str], **more: Any) -> Any:
        own = [f"--user-data-dir={tmp_path}", "--no-first-run", "--no-default-browser-check"]
        started.append(really_start([command[0], *own, *command[1:]], **more))
        return started[-1]

    def give(app_id: str) -> tuple[App, WindowsAppsBackend]:
        names = {"One": {"name": "Invented one"}, "Two": {"name": "Invented two"}}
        listed = json.dumps({"profile": {"info_cache": names}})

        class OwnProfiles(WindowsAppsBackend):
            def profiles(self, app: App) -> Sequence[Profile]:
                return [Profile(each["name"], folder) for folder, each in names.items()]

            def windows(self, app: App) -> Sequence[AppWindow]:
                return [each for each in super().windows(app) if each.id not in users]

        (tmp_path / "Local State").write_text(listed, encoding="utf-8")
        users: set[int] = set()
        apps = OwnProfiles()
        app = next((each for each in apps.apps() if each.id == app_id), None)
        if app is None:
            pytest.skip("the browser is not on this PC")
        users.update(window.id for window in apps.windows(app))
        monkeypatch.setattr(subprocess, "Popen", start)
        return app, apps

    yield give
    monkeypatch.undo()
    for each in started:  # Only the first is still there, with every window of its own.
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(each.pid)], capture_output=True)
        each.wait()


@pytest.mark.parametrize("app_id", ["Chrome", "MSEdge"])
def test_a_browser_opens_a_file_in_each_profile_also_while_it_runs_in_the_other(
    app_id: str,
    own_browsers: Callable[[str], tuple[App, "WindowsAppsBackend"]],
    tmp_path: Path,
) -> None:
    app, apps = own_browsers(app_id)
    page = tmp_path / "a page & more, 100% (it's).html"
    page.write_text("<title>GhostCrawler page</title>", encoding="utf-8")
    actions = [
        OpenAction(app=app.location, profile=profile, with_=str(page))
        for profile in ("invented ONE", "Invented two", "Invented one")
    ]

    results = []
    in_front = []
    for result in perform_all(actions, apps=apps):
        results.append((result.error, result.note))
        front = apps.front_window()
        in_front.append(front.id if front else None)
        time.sleep(1)

    assert results == [(None, None)] * 3
    assert len(set(in_front)) == 3
    titles = [window.title for window in apps.windows(app)]
    assert sum("GhostCrawler page" in title for title in titles) == 3
    # Each profile that was used gets a folder of its own, but the browser takes its time.
    written = [tmp_path / folder / "Preferences" for folder in ("One", "Two")]
    deadline = time.perf_counter() + 20
    while not all(each.exists() for each in written) and time.perf_counter() < deadline:
        time.sleep(0.5)
    assert [each.parent.name for each in written if each.exists()] == ["One", "Two"]


def test_a_store_app_opens_a_file(closing: list[App], tmp_path: Path) -> None:
    app = not_open_yet(NOTEPAD, closing)
    file = tmp_path / "a list & more, 100% (it's) -x.txt"
    file.write_text("milk", encoding="utf-8")
    apps = WindowsAppsBackend()

    [result] = perform_all([OpenAction(app=app.location, with_=str(file))], apps=apps)

    assert result.error is None
    # Its window can be there before the file is. No title is shown, as others may be the user's.
    deadline = time.perf_counter() + 10
    named = False
    while not named and time.perf_counter() < deadline:
        time.sleep(0.2)
        named = any(file.stem in window.title for window in apps.windows(app))
    assert named, f"none of {len(apps.windows(app))} windows has the file's name"


def click(at: Point, **more: Any) -> ClickAction:
    return ClickAction(x=at.x, y=at.y, duration_s=0, wait_before_s=0.5, **more)


def test_nothing_is_pressed_on_another_app_in_the_way(
    windows: tuple[OwnWindow, OwnWindow],
) -> None:
    first, second = windows
    second.cover("itself")

    results = list(perform_all([first.switch(), CLICK], apps=OwnApps()))

    assert results[0].ok
    assert f'is the window "{second.title}"' in (results[1].error or "")


def test_another_window_of_the_same_app_is_not_pressed(
    windows: tuple[OwnWindow, OwnWindow],
) -> None:
    first, _ = windows
    first.cover("another")

    results = list(perform_all([first.switch(), CLICK], apps=OwnApps()))

    assert results[0].ok
    assert 'is the window "GhostCrawler another"' in (results[1].error or "")
    assert first.text() == ""


def test_a_dialog_of_the_window_can_be_pressed(windows: tuple[OwnWindow, OwnWindow]) -> None:
    first, _ = windows
    first.cover("dialog")

    results = list(perform_all([first.switch(), CLICK], apps=OwnApps()))

    assert [result.error for result in results] == [None, None]
    assert first.text() == "dialog"


def test_the_menus_of_the_window_can_be_pressed(windows: tuple[OwnWindow, OwnWindow]) -> None:
    first, _ = windows
    bar, middle = first.menu(), Point(450, 350)
    actions: list[Action] = [
        first.switch(),
        click(bar),
        click(Point(bar.x, bar.y + 35)),
        # This one is opened from a hidden window.
        click(middle, button="right"),
        click(Point(middle.x + 20, middle.y + 15)),
    ]

    results = list(perform_all(actions, apps=OwnApps()))

    assert [result.error for result in results] == [None] * len(actions)
    assert first.text() == "menumenu"


def test_the_invisible_edge_of_the_window_is_not_pressed(
    windows: tuple[OwnWindow, OwnWindow],
) -> None:
    first, _ = windows
    apps = OwnApps()
    area = area_of(own(first, apps).id)
    assert area

    results = list(perform_all([first.switch(), click(Point(area.left - 3, 350))], apps=apps))

    assert results[0].ok
    assert "is the invisible edge of the window" in (results[1].error or "")


def test_only_the_window_switched_to_closes(windows: tuple[OwnWindow, OwnWindow]) -> None:
    first, second = windows
    apps = OwnApps()
    actions: list[Action] = [
        first.switch(),
        CLICK,
        TypeAction(text="one", words_per_minute=600),
        CloseAction(),
        second.switch(),
        CLICK,
        TypeAction(text="two", words_per_minute=600),
    ]

    results = list(perform_all(actions, apps=apps))

    assert [result.error for result in results] == [None] * len(actions)
    titles = [each.title for each in apps.windows(PYTHON)]
    assert first.title not in titles and second.title in titles
    assert second.text() == "two"


def test_a_window_that_asks_something_stays_with_its_question(
    windows: tuple[OwnWindow, OwnWindow],
) -> None:
    first, second = windows
    first.ask_before_closing()
    apps = OwnApps()

    switched, closed = perform_all([first.switch(), CloseAction()], apps=apps)

    assert switched.ok and "may be asking something" in (closed.error or "")
    window = own(first, apps)
    assert apps.is_showing(window) and apps.is_blocked(window)
    assert not apps.is_blocked(own(second, apps))

    # Asking again must not close it with its question.
    _, again = perform_all([first.switch(), CloseAction()], apps=apps)
    assert "has a dialog open" in (again.error or "")
    assert apps.is_showing(window)


@pytest.mark.parametrize("minimised", [False, True])
def test_a_point_measured_from_the_window_hits_the_same_spot_after_it_has_moved(
    windows: tuple[OwnWindow, OwnWindow], minimised: bool
) -> None:
    first, _ = windows
    click = ClickAction(from_="window", x=250, y=150, duration_s=0)
    results = perform_all([first.switch(), click, click], apps=OwnApps())
    assert next(results).ok

    before, spot = next(results), first.clicked()
    first.move()
    if minimised:
        first.minimise()
    after = next(results)

    assert (before.error, after.error) == (None, None)
    assert before.end and after.end == Point(before.end.x + 300, before.end.y + 150)
    assert spot and first.clicked() == spot


@pytest.mark.parametrize("minimised", [False, True])
def test_a_window_is_maximised_and_then_given_a_width_and_height(
    windows: tuple[OwnWindow, OwnWindow], minimised: bool
) -> None:
    first, second = windows
    apps = OwnApps()
    others = apps.visible_area(own(second, apps))
    maximise = first.switch().model_copy(update={"size": "maximised"})
    resize = first.switch().model_copy(update={"size": WindowSize(width=900, height=600)})
    results = perform_all([maximise, resize, first.switch()], apps=apps)

    assert next(results).error is None
    assert apps.is_maximised(own(first, apps))
    if minimised:
        first.minimise()
    for _ in range(2):  # The last Switch has no size, so the window stays as it is.
        assert next(results).error is None
        area = apps.visible_area(own(first, apps))
        assert not apps.is_maximised(own(first, apps))
        assert (area.width, area.height) == (900, 600)
    assert apps.visible_area(own(second, apps)) == others


def test_a_window_near_the_edge_is_moved_so_that_all_of_it_can_be_seen(
    windows: tuple[OwnWindow, OwnWindow],
) -> None:
    first, _ = windows
    first.move()
    apps = OwnApps()
    room = apps.room(own(first, apps))
    # From where the window is now, this would reach past the right and the bottom.
    size = WindowSize(width=room.width - 200, height=room.height - 100)

    [result] = perform_all([first.switch().model_copy(update={"size": size})], apps=apps)

    area = apps.visible_area(own(first, apps))
    assert result.error is None
    assert (area.width, area.height) == (size.width, size.height)
    assert area == area.moved_into(room)


def test_a_size_that_the_window_does_not_allow_is_a_failure(
    windows: tuple[OwnWindow, OwnWindow],
) -> None:
    first, _ = windows
    apps = OwnApps()
    tiny = first.switch().model_copy(update={"size": WindowSize(width=1, height=1)})

    [result] = perform_all([tiny], apps=apps)

    area = apps.visible_area(own(first, apps))
    assert area.width > 1
    assert f"It is {area.width} by {area.height} pixels" in (result.error or "")


def _show_a_window(title: str) -> None:
    """What this file does as a program: open a text box, and answer what is asked about it."""
    import threading
    import tkinter
    from tkinter import messagebox

    real_mouse()
    root = tkinter.Tk()
    root.title(title)
    root.geometry("500x300+200+200")
    box = tkinter.Text(root)
    box.pack(fill="both", expand=True)
    box.focus_set()
    bar, menu, popup = (tkinter.Menu(root, tearoff=False) for _ in range(3))
    for each in (menu, popup):
        each.add_command(label="Write something", command=lambda: box.insert("end", "menu"))
    bar.add_cascade(label="Menu", menu=menu)
    root.config(menu=bar)
    box.bind("<Button-3>", lambda event: popup.tk_popup(event.x_root, event.y_root))

    def cover(what: str) -> None:
        window = tkinter.Toplevel(root)
        window.title(f"GhostCrawler {what}")
        window.geometry("200x150+350+275")
        window.attributes("-topmost", True)
        if what == "dialog":
            window.transient(root)
        press = tkinter.Button(window, command=lambda: box.insert("end", what))
        press.pack(fill="both", expand=True)

    def middle_of_menu() -> str:
        # The size, where the bar or its item is, and more that is not needed.
        info = (wintypes.DWORD * 12)(48)
        frame = wintypes.HWND(int(root.frame(), 16))
        assert ctypes.windll.user32.GetMenuBarInfo(frame, OBJID_MENU, 1, info)
        left, top, right, bottom = info[1:5]
        return f"{(left + right) // 2} {(top + bottom) // 2}"
    clicked = ""

    def note(click: "tkinter.Event[tkinter.Text]") -> None:
        nonlocal clicked
        clicked = f"{click.x} {click.y}"

    box.bind("<Button-1>", note)

    def question() -> None:
        messagebox.askyesnocancel("Question", "Save the changes?", parent=root)

    def answer(asked: str) -> None:
        nonlocal clicked
        if asked == "minimise":
            root.iconify()
        elif asked == "itself":
            root.attributes("-topmost", True)
        elif asked in ("dialog", "another"):
            cover(asked)
        elif asked == "question":
            root.protocol("WM_DELETE_WINDOW", question)
        elif asked == "move":
            root.geometry("+500+350")
            clicked = ""
        root.update()
        said = middle_of_menu() if asked == "menu" else ""
        if asked == "text":
            said = box.get("1.0", "end-1c").replace("\n", " ")
        elif asked == "clicked":
            said = clicked
        print(said, flush=True)

    def listen() -> None:
        for line in sys.stdin:
            root.after(0, answer, line.strip())
        root.after(0, root.destroy)  # The test has ended.

    threading.Thread(target=listen, daemon=True).start()
    root.mainloop()


if __name__ == "__main__":
    _show_a_window(sys.argv[1])
