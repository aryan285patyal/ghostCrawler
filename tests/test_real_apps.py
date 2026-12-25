"""Switches between real windows, and opens real Apps. Run on Windows, with your hands off the
mouse and keyboard: uv run pytest -m real_apps

Only windows that these tests opened are ever used. Those to switch between have a title that no
other window has, and are each of a program of their own: this file. The Apps to open come with
Windows, and a test is skipped if its App is not there or is already open.
"""

import ctypes
import os
import subprocess
import sys
import time
from collections.abc import Iterator, Sequence
from uuid import uuid4

import pytest

from ghostcrawler import (
    Action,
    App,
    AppWindow,
    ClickAction,
    OpenAction,
    SwitchAction,
    TypeAction,
    perform_all,
)
from ghostcrawler.backend import real_mouse

pytestmark = [
    pytest.mark.real_apps,
    pytest.mark.skipif(sys.platform != "win32", reason="needs real Windows Apps"),
]

if sys.platform == "win32":
    from ghostcrawler.windows_apps import WindowsAppsBackend
    from ghostcrawler.windows_of_apps import _program

    PYTHON = App("Python", id="python", location=_program(os.getpid()))
    """What the windows of these tests belong to. It need not be in the Start menu."""

    class OwnApps(WindowsAppsBackend):
        def apps(self) -> Sequence[App]:
            return [PYTHON]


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

    def minimise(self) -> None:
        self._ask("minimise")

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


def _show_a_window(title: str) -> None:
    """What this file does as a program: open a text box, and answer what is asked about it."""
    import threading
    import tkinter

    real_mouse()
    root = tkinter.Tk()
    root.title(title)
    root.geometry("500x300+200+200")
    box = tkinter.Text(root)
    box.pack(fill="both", expand=True)
    box.focus_set()

    def answer(asked: str) -> None:
        if asked == "minimise":
            root.iconify()
        root.update()
        print(box.get("1.0", "end-1c").replace("\n", " ") if asked == "text" else "", flush=True)

    def listen() -> None:
        for line in sys.stdin:
            root.after(0, answer, line.strip())
        root.after(0, root.destroy)  # The test has ended.

    threading.Thread(target=listen, daemon=True).start()
    root.mainloop()


if __name__ == "__main__":
    _show_a_window(sys.argv[1])
