"""Switches between real windows and closes them, each of a program of its own. Run on Windows,
with your hands off the mouse and keyboard: uv run pytest -m real_apps

Only windows that these tests opened are ever used, by a title that no other window has. Each test
runs this file as a program that opens one.
"""

import os
import subprocess
import sys
from collections.abc import Iterator, Sequence
from uuid import uuid4

import pytest

from ghostcrawler import (
    Action,
    App,
    AppWindow,
    ClickAction,
    CloseAction,
    Point,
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

    def move(self) -> None:
        """300 pixels to the right and 150 down."""
        self._ask("move")

    def clicked(self) -> str:
        """Where in the text box the last click was, as the window itself was told."""
        return self._ask("clicked").removesuffix("\n")

    def minimise(self) -> None:
        self._ask("minimise")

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
        if asked == "question":
            root.protocol("WM_DELETE_WINDOW", question)
        if asked == "move":
            root.geometry("+500+350")
            clicked = ""
        root.update()
        answers = {"text": box.get("1.0", "end-1c").replace("\n", " "), "clicked": clicked}
        print(answers.get(asked, ""), flush=True)

    def listen() -> None:
        for line in sys.stdin:
            root.after(0, answer, line.strip())
        root.after(0, root.destroy)  # The test has ended.

    threading.Thread(target=listen, daemon=True).start()
    root.mainloop()


if __name__ == "__main__":
    _show_a_window(sys.argv[1])
