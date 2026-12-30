"""Switching to a window, and working in it from then on."""

from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from ghostcrawler import (
    Action,
    ActionError,
    ActionResult,
    App,
    ClickAction,
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeWindow,
    HoldAction,
    MouseSettings,
    MouseStopped,
    MoveAction,
    Point,
    SwitchAction,
    TypeAction,
    Window,
    perform_all,
    write_actions,
)
from ghostcrawler.action_file import read_actions
from ghostcrawler.backend import StopCheck
from ghostcrawler.cli import main

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
OTHER_NOTES = App("notes", id="other", location=r"C:\Old tools\notes.exe")
BROWSER = App("Browser", id="browser", location=r"C:\Tools\browser.exe")
CLICK = ClickAction(x=30, y=40, duration_s=0)


class Desk:
    """A PC with a fake for everything. A browser is in front of a window with notes."""

    def __init__(self) -> None:
        self.mouse = FakeMouseBackend()
        self.keyboard = FakeKeyboardBackend()
        self.browser = FakeWindow(BROWSER, "Example page")
        self.notes = FakeWindow(NOTES, "Shopping list - Notes")
        self.apps = FakeAppsBackend([NOTES, BROWSER], [self.browser, self.notes])

    def run(self, *actions: Action) -> list[ActionResult]:
        return list(perform_all(actions, self.mouse, keyboard=self.keyboard, apps=self.apps))

    @property
    def pressed(self) -> bool:
        return any(what == "press" for what, _ in self.mouse.calls)


@pytest.fixture
def desk() -> Desk:
    return Desk()


def test_a_switch_brings_the_window_to_the_front_for_what_follows(desk: Desk) -> None:
    results = desk.run(SwitchAction(app="notes"), CLICK, TypeAction(text="milk"))

    assert [result.error for result in results] == [None, None, None]
    assert desk.apps.front is desk.notes
    assert results[0].start == results[0].end == Point(0, 0)
    assert results[1].end == Point(30, 40)
    assert "".join(desk.keyboard.typed) == "milk"


def test_any_part_of_the_title_chooses_between_windows(desk: Desk) -> None:
    other = FakeWindow(NOTES, "Diary - Notes")
    desk.apps.open.append(other)

    [result] = desk.run(SwitchAction(app="Notes", title="DIARY"))

    assert result.ok
    assert desk.apps.front is other


def test_several_windows_that_fit_are_listed_and_none_is_chosen(desk: Desk) -> None:
    desk.apps.open.append(FakeWindow(NOTES, "Diary - Notes"))

    [result] = desk.run(SwitchAction(app="Notes"), CLICK)

    assert result.error == (
        "Several windows of Notes fit. Give a part of the title that only one has:\n"
        "Shopping list - Notes\n"
        "Diary - Notes"
    )
    assert desk.apps.front is desk.browser


def test_a_title_that_no_window_has_is_refused_with_those_there_are(desk: Desk) -> None:
    [result] = desk.run(SwitchAction(app="Notes", title="Recipes"), CLICK)

    assert result.error == (
        'No window of Notes has "Recipes" in its title. It has:\nShopping list - Notes'
    )


def test_an_app_without_a_window_must_be_opened_first(desk: Desk) -> None:
    desk.apps.open.remove(desk.notes)

    [result] = desk.run(SwitchAction(app="Notes"), CLICK)

    assert result.error == "Notes has no window to switch to. Open it first"


def test_a_minimised_window_is_restored(desk: Desk) -> None:
    desk.notes.minimised = True

    [result] = desk.run(SwitchAction(app="Notes"))

    assert result.ok
    assert desk.apps.front is desk.notes and not desk.notes.minimised


def test_a_window_may_come_a_little_late(desk: Desk) -> None:
    desk.notes.comes_after = 20

    [result] = desk.run(SwitchAction(app="Notes"))

    assert result.ok
    assert desk.apps.front is desk.notes


def test_the_window_is_brought_back_before_each_action(desk: Desk) -> None:
    actions: list[Action] = [
        SwitchAction(app="Notes"),
        CLICK,
        TypeAction(text="a"),
        MoveAction(x=1, y=1),
    ]
    in_front = []

    for result in perform_all(actions, desk.mouse, keyboard=desk.keyboard, apps=desk.apps):
        assert result.ok
        in_front.append(desk.apps.front)
        desk.apps.front = desk.browser
        desk.notes.minimised = True

    assert in_front == [desk.notes] * 4


def test_a_dialog_of_the_window_stays_in_front(desk: Desk) -> None:
    dialog = FakeWindow(NOTES, "Save as", belongs_to=desk.notes)
    desk.apps.open.append(dialog)
    results = perform_all([SwitchAction(app="Notes"), CLICK], desk.mouse, apps=desk.apps)
    next(results)
    desk.apps.front = dialog

    assert next(results).ok
    assert desk.apps.front is dialog


def test_another_window_of_the_same_app_does_not_count(desk: Desk) -> None:
    other = FakeWindow(NOTES, "Diary - Notes")
    desk.apps.open.append(other)
    switch = SwitchAction(app="Notes", title="shopping")
    results = perform_all([switch, CLICK], desk.mouse, apps=desk.apps)
    next(results)
    desk.apps.front = other

    assert next(results).ok
    assert desk.apps.front is desk.notes


def test_the_window_is_in_front_while_something_is_looked_for_and_after(desk: Desk) -> None:
    seen = []

    def finder(_: str, __: int | None) -> Point:
        seen.append(desk.apps.front)
        desk.apps.front = desk.browser
        return Point(7, 8)

    actions: list[Action] = [SwitchAction(app="Notes"), ClickAction(find="the button")]

    results = list(perform_all(actions, desk.mouse, finder=finder, apps=desk.apps))

    assert results[1].ok and results[1].end == Point(7, 8)
    assert seen == [desk.notes]
    assert desk.apps.front is desk.notes


def vanish(window: FakeWindow) -> None:
    window.showing = False


def refuse(window: FakeWindow) -> None:
    window.comes_to_front = False


def gain_rights(window: FakeWindow) -> None:
    window.administrator = True


@pytest.mark.parametrize("second", [CLICK, TypeAction(text="secret"), HoldAction(hold_s=1)])
@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (vanish, "is not there any more"),
        (refuse, "Windows did not bring the window"),
        (gain_rights, "runs as administrator"),
    ],
)
def test_nothing_is_done_if_the_window_cannot_be_used(
    desk: Desk, second: Action, change: Callable[[FakeWindow], None], reason: str
) -> None:
    results = perform_all(
        [SwitchAction(app="Notes"), second, CLICK],
        desk.mouse,
        keyboard=desk.keyboard,
        apps=desk.apps,
    )
    assert next(results).ok
    desk.apps.front = desk.browser
    change(desk.notes)

    [failed] = results

    assert not failed.ok
    assert reason in (failed.error or "") and "Shopping list - Notes" in (failed.error or "")
    assert not desk.pressed and not desk.mouse.moves and not desk.keyboard.typed


@pytest.mark.parametrize("change", [refuse, gain_rights])
def test_a_switch_itself_fails_if_the_window_cannot_be_used(
    desk: Desk, change: Callable[[FakeWindow], None]
) -> None:
    change(desk.notes)

    [result] = desk.run(SwitchAction(app="Notes"), CLICK)

    assert not result.ok and not desk.pressed


def test_a_later_switch_changes_the_window(desk: Desk) -> None:
    results = desk.run(SwitchAction(app="Notes"), SwitchAction(app="Browser"), CLICK)

    assert all(result.ok for result in results)
    assert desk.apps.front is desk.browser


def test_the_working_window_lasts_for_one_run(desk: Desk) -> None:
    desk.run(SwitchAction(app="Notes"))
    desk.apps.front = desk.browser

    [result] = desk.run(CLICK)

    assert result.ok
    assert desk.apps.front is desk.browser


def test_typing_stops_if_another_window_comes_to_the_front(desk: Desk) -> None:
    class Interrupted(FakeKeyboardBackend):
        def type_character(self, character: str) -> None:
            super().type_character(character)
            if len(self.typed) == 3:
                self.window = Window(9, "Message")

    desk.keyboard = Interrupted()

    _, typing = desk.run(SwitchAction(app="Notes"), TypeAction(text="secret", typos=0))

    assert typing.typed_characters == 3
    assert typing.error == (
        'Typed only 3 of 6 characters, because the window "Message" came to the front'
    )


def test_nothing_is_typed_if_another_window_comes_just_before_the_first_character(
    desk: Desk,
) -> None:
    class Interrupted(FakeKeyboardBackend):
        def front_window(self) -> Window | None:
            desk.apps.front = desk.browser
            return super().front_window()

    desk.keyboard = Interrupted()

    _, typing = desk.run(SwitchAction(app="Notes"), TypeAction(text="secret"))

    assert not typing.ok and not desk.keyboard.typed


def test_unknown_and_ambiguous_apps_are_refused_before_anything_starts(desk: Desk) -> None:
    desk.apps = FakeAppsBackend([NOTES, OTHER_NOTES, BROWSER], [desk.browser])

    with pytest.raises(ActionError, match="^Action 2: app: There is no App called"):
        desk.run(CLICK, SwitchAction(app="Notse"))
    with pytest.raises(ActionError, match="^Action 2: app: Several Apps are called"):
        desk.run(CLICK, SwitchAction(app="Notes"))

    assert desk.mouse.calls == []


@pytest.mark.parametrize("app", [NOTES, OTHER_NOTES])
def test_of_two_apps_with_one_name_each_is_chosen_by_its_location(desk: Desk, app: App) -> None:
    mine, other = FakeWindow(NOTES, "Mine"), FakeWindow(OTHER_NOTES, "Other")
    desk.apps = FakeAppsBackend([NOTES, OTHER_NOTES], [mine, other])

    [result] = desk.run(SwitchAction(app=app.location.upper()))

    assert result.ok
    assert desk.apps.front is (mine if app is NOTES else other)


def test_the_apps_are_not_asked_for_without_need() -> None:
    class NoApps(FakeAppsBackend):
        def __getattribute__(self, name: str) -> object:
            raise AssertionError("Lists without Apps work as they did")

    results = perform_all(
        [CLICK, HoldAction(hold_s=0), MoveAction(x=5, y=5, hold="left"), TypeAction(text="a")],
        FakeMouseBackend(),
        keyboard=FakeKeyboardBackend(),
        apps=NoApps.__new__(NoApps),
    )

    assert all(result.ok for result in results)


@pytest.mark.parametrize("action", [SwitchAction(app="Notes"), CLICK])
def test_a_stop_ends_the_wait_for_a_window(desk: Desk, action: Action) -> None:
    class Impatient(FakeMouseBackend):
        def escape_pressed(self) -> bool:
            return ("wait", 0.01) in self.calls

    desk.mouse = Impatient()
    results = perform_all([SwitchAction(app="Notes"), CLICK], desk.mouse, apps=desk.apps)
    if action is CLICK:
        next(results)
        desk.apps.front = desk.browser
    desk.notes.comes_to_front = False

    with pytest.raises(MouseStopped, match="Esc"):
        next(results)
    assert not desk.pressed


def test_moving_the_mouse_ends_the_wait_too(desk: Desk) -> None:
    class Pushed(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            self._position = Point(self._position.x + 30, 0)
            super().wait(seconds, check)

    desk.mouse = Pushed()
    desk.notes.comes_to_front = False

    with pytest.raises(MouseStopped, match="by hand"):
        desk.run(SwitchAction(app="Notes"))


def test_a_switch_waits_only_if_it_says_so_itself(desk: Desk) -> None:
    waiting = MouseSettings(wait_before_s=5, wait_after_s=5)
    actions = [SwitchAction(app="Browser"), SwitchAction(app="Browser", wait_after_s=2)]

    results = perform_all(actions, desk.mouse, waiting, apps=desk.apps)

    assert all(result.ok for result in results)
    assert desk.mouse.calls == [("wait", 2)]


def test_a_switch_can_be_written_to_a_file_and_read_back() -> None:
    actions: list[Action] = [SwitchAction(app="Notes", title="List"), SwitchAction(app="Notes")]

    text = write_actions(actions)

    assert text.startswith("actions:\n  - type: switch\n    app: Notes\n    title: List\n")
    assert read_actions(text) == actions


# The command line


def file_with(folder: Path, *actions: Action) -> str:
    file = folder / "list.yaml"
    file.write_text(write_actions(actions), encoding="utf-8")
    return str(file)


def test_the_command_switches(desk: Desk, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["app", "switch", "notes", "--title", "shop"], desk.mouse, apps=desk.apps)

    assert code == 0
    assert capsys.readouterr().out == "Switched to notes\n"
    assert desk.apps.front is desk.notes


@pytest.mark.parametrize(
    ("command", "reason"),
    [
        (["Notse"], 'There is no App called "Notse". Similar names:\nNotes\n'),
        (["Notes", "--title", "x"], "No window of Notes has"),
        ([""], "app: String should have at least 1 character"),
    ],
)
def test_the_command_says_why_not(
    desk: Desk, capsys: pytest.CaptureFixture[str], command: list[str], reason: str
) -> None:
    assert main(["app", "switch", *command], desk.mouse, apps=desk.apps) == 1
    assert capsys.readouterr().err.startswith(f"Error: {reason}")


def test_a_file_with_a_switch_runs(
    desk: Desk, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = file_with(tmp_path, SwitchAction(app="Notes"), CLICK, TypeAction(text="milk"))

    assert main(["run", file], desk.mouse, keyboard=desk.keyboard, apps=desk.apps) == 0

    assert capsys.readouterr().out.splitlines()[0] == "1. Switched to Notes"
    assert desk.apps.front is desk.notes
    assert desk.pressed and "".join(desk.keyboard.typed) == "milk"


@pytest.mark.parametrize("options", [[], ["--check"]])
def test_a_file_with_an_unknown_app_is_refused_before_it_starts(
    desk: Desk, tmp_path: Path, capsys: pytest.CaptureFixture[str], options: list[str]
) -> None:
    file = file_with(tmp_path, CLICK, SwitchAction(app="Notse"))

    assert main(["run", file, *options], desk.mouse, apps=desk.apps) == 1

    assert capsys.readouterr().err.startswith('Error: Action 2: app: There is no App called "Not')
    assert desk.mouse.calls == []


def test_checking_does_not_look_for_the_window(desk: Desk, tmp_path: Path) -> None:
    desk.apps.open.clear()

    file = file_with(tmp_path, SwitchAction(app="Notes"))

    assert main(["run", file, "--check"], desk.mouse, apps=desk.apps) == 0


def test_a_check_says_so_if_the_apps_cannot_be_listed(
    desk: Desk, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    class RefusingApps(FakeAppsBackend):
        def apps(self) -> Sequence[App]:
            raise OSError("Windows refused")

    file = file_with(tmp_path, SwitchAction(app="Notes"))

    assert main(["run", file, "--check"], desk.mouse, apps=RefusingApps()) == 0
    assert capsys.readouterr().err == "Could not check the Apps: Windows refused\n"
