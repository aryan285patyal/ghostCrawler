"""Closing the Working window, and the orders of Actions that make no sense."""

from pathlib import Path

import pytest

from ghostcrawler import (
    Action,
    ActionError,
    ActionResult,
    App,
    ClickAction,
    CloseAction,
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeWindow,
    MouseSettings,
    MouseStopped,
    Point,
    SwitchAction,
    TypeAction,
    perform,
    perform_all,
    write_actions,
)
from ghostcrawler.backend import StopCheck
from ghostcrawler.cli import main

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
BROWSER = App("Browser", id="browser", location=r"C:\Tools\browser.exe")
CLICK = ClickAction(x=30, y=40, duration_s=0)


class Desk:
    """A PC with a fake for everything. A browser is in front of two windows with notes."""

    def __init__(self) -> None:
        self.mouse = FakeMouseBackend()
        self.keyboard = FakeKeyboardBackend()
        self.browser = FakeWindow(BROWSER, "Example page")
        self.notes = FakeWindow(NOTES, "Shopping list - Notes")
        self.diary = FakeWindow(NOTES, "Diary - Notes")
        self.apps = FakeAppsBackend([NOTES, BROWSER], [self.browser, self.notes, self.diary])

    def run(self, *actions: Action) -> list[ActionResult]:
        return list(perform_all(actions, self.mouse, keyboard=self.keyboard, apps=self.apps))


@pytest.fixture
def desk() -> Desk:
    return Desk()


SWITCH = SwitchAction(app="Notes", title="shopping")


def test_a_close_closes_only_the_working_window(desk: Desk) -> None:
    results = desk.run(SWITCH, TypeAction(text="milk"), CloseAction())

    assert [result.error for result in results] == [None, None, None]
    assert not desk.notes.showing
    assert desk.diary.showing and desk.browser.showing


def test_a_window_that_asks_something_is_left_open_with_its_question(desk: Desk) -> None:
    desk.notes.asks_before_closing = True

    _, failed = desk.run(SWITCH, CloseAction(), SWITCH)

    assert failed.error == (
        'The window "Shopping list - Notes" did not close within 5 seconds. The App may be '
        "asking something, such as whether to save changes. Nothing was answered or forced"
    )
    assert desk.notes.showing
    [question] = [each for each in desk.apps.open if each.belongs_to is desk.notes]
    assert question.showing and desk.apps.front is question
    assert desk.mouse.calls and all(what == "wait" for what, _ in desk.mouse.calls)
    assert not desk.keyboard.typed


@pytest.mark.parametrize("answer", ["do not save", "cancel"])
def test_the_user_may_answer_the_question_with_a_key_meanwhile(desk: Desk, answer: str) -> None:
    class Answered(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            super().wait(seconds, check)
            if len(self.calls) == 300:  # After 3 seconds, with a key.
                desk.apps.front = desk.notes
                desk.apps.open.pop(0)
                desk.notes.showing = answer == "cancel"

    desk.mouse = Answered()
    desk.notes.asks_before_closing = True

    _, closed = desk.run(SWITCH, CloseAction())

    assert closed.ok == (answer == "do not save")
    assert ("did not close" in (closed.error or "")) == (answer == "cancel")


def test_a_window_with_a_dialog_open_already_is_not_asked(desk: Desk) -> None:
    # Its X button would do nothing, but asked in another way it could close with the dialog.
    dialog = FakeWindow(NOTES, "Save as", belongs_to=desk.notes)
    desk.apps.open.append(dialog)

    _, failed = desk.run(SWITCH, CloseAction())

    assert failed.error == (
        'The window "Shopping list - Notes" has a dialog open, which must be answered before it '
        "can close"
    )
    assert desk.notes.showing and dialog.showing


def test_a_window_may_take_a_moment_to_close(desk: Desk) -> None:
    desk.notes.closes_after = 20

    results = desk.run(SWITCH, CloseAction(), SwitchAction(app="Notes"))

    assert all(result.ok for result in results)
    assert not desk.notes.showing
    assert desk.apps.front is desk.diary


def test_a_window_that_has_gone_already_cannot_be_closed(desk: Desk) -> None:
    results = perform_all([SWITCH, CloseAction()], desk.mouse, apps=desk.apps)
    next(results)
    desk.notes.showing = False

    assert next(results).error == 'The window "Shopping list - Notes" is not there any more'


def test_a_close_on_its_own_has_nothing_to_close(desk: Desk) -> None:
    result = perform(CloseAction(), desk.mouse, apps=desk.apps)

    assert result.error == "There is no window to close. An Open or Switch must come first"
    assert all(each.showing for each in desk.apps.open)


def test_a_stop_ends_the_wait_for_the_window_to_close(desk: Desk) -> None:
    class Impatient(FakeMouseBackend):
        def escape_pressed(self) -> bool:
            return ("wait", 0.01) in self.calls

    desk.mouse = Impatient()
    desk.notes.asks_before_closing = True

    with pytest.raises(MouseStopped, match="Esc"):
        desk.run(SWITCH, CloseAction())


def test_moving_the_mouse_to_answer_is_a_stop_like_any_other(desk: Desk) -> None:
    class Pushed(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            self._position = Point(self._position.x + 30, 0)
            super().wait(seconds, check)

    desk.mouse = Pushed()
    desk.notes.asks_before_closing = True

    with pytest.raises(MouseStopped, match="by hand"):
        desk.run(SWITCH, CloseAction())
    assert desk.notes.showing


def test_a_close_waits_only_if_it_says_so_itself(desk: Desk) -> None:
    waiting = MouseSettings(wait_before_s=5, wait_after_s=5)
    actions: list[Action] = [SWITCH, CloseAction(wait_before_s=2)]

    results = list(perform_all(actions, desk.mouse, waiting, apps=desk.apps))

    assert all(result.ok for result in results)
    assert ("wait", 2) in desk.mouse.calls and ("wait", 5) not in desk.mouse.calls


# The order


@pytest.mark.parametrize("second", [CLICK, TypeAction(text="secret"), CloseAction()])
def test_after_a_close_must_come_an_open_or_switch(desk: Desk, second: Action) -> None:
    with pytest.raises(ActionError) as refused:
        desk.run(CLICK, SWITCH, CloseAction(), second)

    assert str(refused.value) == (
        "Action 4: The window has just been closed. An Open or Switch must come first"
    )
    assert desk.mouse.calls == [] and desk.notes.showing


@pytest.mark.parametrize("before", [[], [CLICK, TypeAction(text="milk")]])
def test_a_close_needs_an_open_or_switch_before_it(desk: Desk, before: list[Action]) -> None:
    with pytest.raises(ActionError) as refused:
        desk.run(*before, CloseAction(), SWITCH)

    assert str(refused.value) == (
        f"Action {len(before) + 1}: There is no window to close. An Open or Switch must come first"
    )
    assert desk.mouse.calls == [] and not desk.keyboard.typed


def test_several_windows_can_be_used_and_closed_in_one_list(desk: Desk) -> None:
    results = desk.run(
        CLICK,
        SWITCH,
        SwitchAction(app="Notes", title="diary"),
        CloseAction(),
        SWITCH,
        CLICK,
        CloseAction(),
    )

    assert [result.error for result in results] == [None] * 7
    assert [each.showing for each in desk.apps.open] == [True, False, False]


# The command line


def test_a_file_with_a_close_runs(
    desk: Desk, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "list.yaml"
    actions: list[Action] = [SWITCH, TypeAction(text="milk"), CloseAction()]
    file.write_text(write_actions(actions), encoding="utf-8")

    assert file.read_text(encoding="utf-8").endswith("  - type: close\n")
    assert main(["run", str(file)], desk.mouse, keyboard=desk.keyboard, apps=desk.apps) == 0

    assert capsys.readouterr().out.splitlines()[-1] == "3. Closed the window"
    assert "".join(desk.keyboard.typed) == "milk" and not desk.notes.showing


@pytest.mark.parametrize("options", [[], ["--check"]])
def test_a_file_in_an_impossible_order_is_refused_before_it_starts(
    desk: Desk, tmp_path: Path, capsys: pytest.CaptureFixture[str], options: list[str]
) -> None:
    file = tmp_path / "list.yaml"
    file.write_text(write_actions([SWITCH, CloseAction(), CLICK]), encoding="utf-8")

    assert main(["run", str(file), *options], desk.mouse, apps=desk.apps) == 1

    assert capsys.readouterr().err == (
        "Error: Action 3: The window has just been closed. An Open or Switch must come first\n"
    )
    assert desk.mouse.calls == [] and desk.apps.front is desk.browser


def test_the_command_closes_one_window(desk: Desk, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["app", "close", "notes", "--title", "shop"], desk.mouse, apps=desk.apps)

    assert code == 0
    assert capsys.readouterr().out == "Closed the window of notes\n"
    assert [each.showing for each in desk.apps.open] == [True, False, True]


@pytest.mark.parametrize(
    ("command", "reason"),
    [
        (["Notse"], 'There is no App called "Notse". Similar names:\nNotes\n'),
        (["Notes"], "Several windows of Notes fit."),
        (["Notes", "--title", "diary"], 'The window "Diary - Notes" did not close within'),
        ([""], "app: String should have at least 1 character"),
    ],
)
def test_the_command_says_why_not(
    desk: Desk, capsys: pytest.CaptureFixture[str], command: list[str], reason: str
) -> None:
    desk.diary.asks_before_closing = True

    assert main(["app", "close", *command], desk.mouse, apps=desk.apps) == 1
    printed = capsys.readouterr()
    assert printed.err.startswith(f"Error: {reason}") and not printed.out
    assert all(each.showing for each in desk.apps.open)


def test_a_stop_ends_the_command(desk: Desk, capsys: pytest.CaptureFixture[str]) -> None:
    class Impatient(FakeMouseBackend):
        def escape_pressed(self) -> bool:
            return ("wait", 0.01) in self.calls

    desk.notes.asks_before_closing = True

    command = ["app", "close", "Notes", "--title", "shopping"]
    assert main(command, Impatient(), apps=desk.apps) == 3
    assert capsys.readouterr().err == "Stopped: Esc was pressed\n"
