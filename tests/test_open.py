"""Opening an App in a new window, and working in it from then on."""

import threading
from collections.abc import Sequence
from pathlib import Path

import pytest

from ghostcrawler import (
    Action,
    ActionError,
    ActionResult,
    App,
    AppsSettings,
    AppWindow,
    Area,
    ClickAction,
    CloseAction,
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeWindow,
    MouseStopped,
    OpenAction,
    Point,
    SwitchAction,
    TypeAction,
    load_apps_settings,
    perform,
    perform_all,
    write_actions,
)
from ghostcrawler.action_file import ActionFileError, read_actions
from ghostcrawler.cli import main

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
OTHER_NOTES = App("notes", id="other", location=r"C:\Old tools\notes.exe")
BROWSER = App("Browser", id="browser", location=r"C:\Tools\browser.exe")
CLICK = ClickAction(x=30, y=40, duration_s=0)
ONE_WINDOW = "No new window came, so the one that was already open is used"


class Desk:
    """A PC with a fake for everything. A browser is in front of a window with notes."""

    def __init__(self) -> None:
        self.mouse = FakeMouseBackend()
        self.keyboard = FakeKeyboardBackend()
        self.browser = FakeWindow(BROWSER, "Example page")
        self.notes = FakeWindow(NOTES, "Shopping list - Notes")
        self.apps = FakeAppsBackend([NOTES, BROWSER], [self.browser, self.notes])

    def run(self, *actions: Action, open_timeout_s: float = 30) -> list[ActionResult]:
        return list(
            perform_all(
                actions,
                self.mouse,
                keyboard=self.keyboard,
                apps=self.apps,
                apps_settings=AppsSettings(open_timeout_s=open_timeout_s),
            )
        )

    @property
    def pressed(self) -> bool:
        return any(what == "press" for what, _ in self.mouse.calls)

    @property
    def waited_s(self) -> float:
        return sum(value for _, value in self.mouse.calls if isinstance(value, float))


@pytest.fixture
def desk() -> Desk:
    return Desk()


def test_a_new_window_opens_although_there_is_one_and_what_follows_goes_to_it(desk: Desk) -> None:
    results = perform_all(
        [OpenAction(app="notes"), CLICK, TypeAction(text="milk")],
        desk.mouse,
        keyboard=desk.keyboard,
        apps=desk.apps,
    )

    opened = next(results)
    assert opened.ok and opened.note is None
    new = desk.apps.front
    assert new and new.app == NOTES and new is not desk.notes
    desk.apps.front = desk.notes  # Another window of the same App.
    clicked, typed = results
    assert clicked.ok and typed.ok
    assert desk.apps.front is new
    assert desk.pressed and "".join(desk.keyboard.typed) == "milk"


def test_a_window_may_come_late_and_behind_the_others(desk: Desk) -> None:
    desk.apps.opens = FakeWindow(NOTES, "New", comes_after=3)
    desk.apps.opens_after = 100

    [result] = desk.run(OpenAction(app="Notes"))

    assert result.ok
    assert desk.apps.front and desk.apps.front.title == "New"
    assert 4 < desk.waited_s < 6


def test_a_window_that_never_comes_is_a_failure(desk: Desk) -> None:
    desk.apps.opens_after = None
    desk.apps.open.remove(desk.notes)

    [result] = desk.run(OpenAction(app="Notes"), CLICK)

    assert result.error == "No window of Notes came within 30 seconds"
    assert 29 < desk.waited_s < 31
    assert not desk.pressed


def test_the_failure_says_how_to_use_a_window_that_was_open_already(desk: Desk) -> None:
    desk.apps.opens_after = None

    [result] = desk.run(OpenAction(app="Notes"), CLICK)

    assert result.error == (
        "No new window of Notes came within 30 seconds. "
        "To use one that is already open, use Switch"
    )


def test_a_window_is_used_only_once_it_responds(desk: Desk) -> None:
    desk.apps.opens = FakeWindow(NOTES, "New", responds_after=100)

    [result] = desk.run(OpenAction(app="Notes"))

    assert result.ok
    assert 4 < desk.waited_s < 6


def test_a_window_that_never_responds_is_a_failure(desk: Desk) -> None:
    desk.apps.opens = FakeWindow(NOTES, "New", responds_after=None)

    [result] = desk.run(OpenAction(app="Notes"), CLICK)

    assert result.error == 'The window "New" of Notes did not respond within 30 seconds'
    assert not desk.pressed


@pytest.mark.parametrize("minimised", [False, True])
def test_an_app_that_allows_one_window_gives_that_one_and_says_so(
    desk: Desk, minimised: bool
) -> None:
    desk.apps.one_window = [NOTES]
    desk.notes.minimised = minimised

    result, clicked = desk.run(OpenAction(app="Notes"), CLICK)

    assert result.ok and clicked.ok
    assert result.note == ONE_WINDOW
    assert desk.apps.front is desk.notes and not desk.notes.minimised


def test_the_one_window_may_have_been_in_front_all_along(desk: Desk) -> None:
    desk.apps.one_window = [NOTES]

    first, second = desk.run(OpenAction(app="Notes"), OpenAction(app="Notes"))

    assert first.ok and second.ok and second.note == ONE_WINDOW


@pytest.mark.parametrize("in_front", [False, True])
def test_a_new_window_is_preferred_even_if_an_old_one_comes_first(
    desk: Desk, in_front: bool
) -> None:
    class RaisesTheOldOne(FakeAppsBackend):
        def open_app(self, app: App) -> None:
            super().open_app(app)
            self.front = desk.notes

    desk.apps = RaisesTheOldOne([NOTES], [desk.browser, desk.notes])
    desk.apps.opens_after = 20
    if in_front:
        desk.apps.front = desk.notes

    [result] = desk.run(OpenAction(app="Notes"))

    assert result.ok and result.note is None
    assert desk.apps.front is not desk.notes


def test_a_window_that_goes_again_is_not_the_one(desk: Desk) -> None:
    """As the picture that some Apps show while they start."""
    main_window = FakeWindow(NOTES, "Notes")

    class ShowsAPictureFirst(FakeAppsBackend):
        def has_more_rights(self, window: AppWindow) -> bool:
            if window.title == "Starting" and picture.showing:
                picture.showing = False
                self.open.append(main_window)
            return super().has_more_rights(window)

    desk.apps = ShowsAPictureFirst([NOTES], [desk.browser])
    picture = desk.apps.opens = FakeWindow(NOTES, "Starting")

    [result] = desk.run(OpenAction(app="Notes"))

    assert result.ok
    assert desk.apps.front is main_window


def test_a_window_that_gets_busy_again_is_waited_for(desk: Desk) -> None:
    """Windows does not bring one that hangs to the front."""
    new = FakeWindow(NOTES, "New", comes_to_front=False)

    class BusyAgain(FakeAppsBackend):
        def bring_to_front(self, window: AppWindow) -> None:
            super().bring_to_front(window)
            if not new.comes_to_front:
                new.comes_to_front, new.responds_after = True, 50

    desk.apps = BusyAgain([NOTES], [desk.browser])
    desk.apps.opens = new

    [result] = desk.run(OpenAction(app="Notes"))

    assert result.ok
    assert desk.apps.front is new


def test_a_short_limit_still_gives_the_one_window(desk: Desk) -> None:
    desk.apps.one_window = [NOTES]

    [result] = desk.run(OpenAction(app="Notes", timeout_s=1))

    assert result.ok and result.note == ONE_WINDOW


def test_a_short_limit_does_not_take_a_window_that_only_was_in_front(desk: Desk) -> None:
    desk.apps.front = desk.notes
    desk.apps.opens_after = None

    [result] = desk.run(OpenAction(app="Notes", timeout_s=1), CLICK)

    assert not result.ok and not desk.pressed


@pytest.mark.parametrize(
    ("window", "reason"),
    [
        (FakeWindow(NOTES, "New", administrator=True, responds_after=None), "as administrator"),
        (FakeWindow(NOTES, "New", comes_to_front=False), "did not bring the window"),
    ],
)
def test_a_window_that_cannot_be_used_is_a_failure(
    desk: Desk, window: FakeWindow, reason: str
) -> None:
    desk.apps.opens = window

    [result] = desk.run(OpenAction(app="Notes"), CLICK)

    assert reason in (result.error or "")
    assert not desk.pressed


def test_a_refusal_to_open_is_explained(desk: Desk) -> None:
    class Refusing(FakeAppsBackend):
        def open_app(self, app: App) -> None:
            raise OSError("The file is gone")

    desk.apps = Refusing([NOTES])

    [result] = desk.run(OpenAction(app="Notes"), CLICK)

    assert result.error == "Windows could not open Notes: The file is gone"


@pytest.mark.parametrize("timeouts", [(5.0, None), (30.0, 5.0)])
def test_the_limit_is_the_actions_own_or_the_setting(
    desk: Desk, timeouts: tuple[float, float | None]
) -> None:
    setting, own = timeouts
    desk.apps.opens_after = None

    [result] = desk.run(OpenAction(app="Notes", timeout_s=own), open_timeout_s=setting)

    assert "within 5 seconds" in (result.error or "")
    assert 4 < desk.waited_s < 6


def test_a_stop_ends_the_wait_and_leaves_the_app(desk: Desk) -> None:
    class Impatient(FakeMouseBackend):
        def escape_pressed(self) -> bool:
            return len(self.calls) > 3

    desk.mouse = Impatient()
    desk.apps.opens = FakeWindow(NOTES, "New", responds_after=None)

    with pytest.raises(MouseStopped, match="Esc"):
        desk.run(OpenAction(app="Notes"), CLICK)

    assert desk.apps.open[0].title == "New" and desk.apps.open[0].showing


def test_a_stop_is_noticed_while_windows_is_still_starting_the_app(desk: Desk) -> None:
    may_finish = threading.Event()

    class Slow(FakeAppsBackend):
        def open_app(self, app: App) -> None:
            may_finish.wait(10)

    class Impatient(FakeMouseBackend):
        def escape_pressed(self) -> bool:
            return bool(self.calls)

    desk.mouse = Impatient()
    desk.apps = Slow([NOTES])
    try:
        with pytest.raises(MouseStopped, match="Esc"):
            desk.run(OpenAction(app="Notes"))
    finally:
        may_finish.set()


def test_unknown_and_ambiguous_apps_are_refused_before_anything_starts(desk: Desk) -> None:
    desk.apps = FakeAppsBackend([NOTES, OTHER_NOTES])

    with pytest.raises(ActionError, match="^Action 2: app: There is no App called"):
        desk.run(CLICK, OpenAction(app="Notse"))
    with pytest.raises(ActionError, match="^Action 2: app: Several Apps are called"):
        desk.run(CLICK, OpenAction(app="Notes"))

    assert desk.mouse.calls == [] and desk.apps.open == []


@pytest.mark.parametrize("app", [NOTES, OTHER_NOTES])
def test_of_two_apps_with_one_name_each_is_opened_by_its_location(desk: Desk, app: App) -> None:
    desk.apps = FakeAppsBackend([NOTES, OTHER_NOTES])

    [result] = desk.run(OpenAction(app=app.location.upper()))

    assert result.ok
    assert [window.app for window in desk.apps.open] == [app]


def test_one_open_alone_works_from_python(desk: Desk) -> None:
    assert perform(OpenAction(app="Notes"), desk.mouse, apps=desk.apps).ok
    assert len(desk.apps.open) == 3


def test_an_open_can_be_written_to_a_file_and_read_back() -> None:
    actions: list[Action] = [OpenAction(app="Notes", timeout_s=5), OpenAction(app="Notes")]

    text = write_actions(actions)

    assert text.startswith("actions:\n  - type: open\n    app: Notes\n    timeout_s: 5")
    assert read_actions(text) == actions


@pytest.mark.parametrize("field", ["app: ''", "app: Notes, timeout_s: 0", "app: Notes, x: 1"])
def test_mistakes_in_a_file_are_refused(field: str) -> None:
    with pytest.raises(ActionFileError, match="^Action 1: "):
        read_actions(f"actions: [{{type: open, {field}}}]")


# The command line and the setting


def test_the_command_opens(desk: Desk, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["app", "open", "notes"], desk.mouse, apps=desk.apps) == 0

    assert capsys.readouterr().out == "Opened notes\n"
    assert desk.apps.front is desk.apps.open[0] and len(desk.apps.open) == 3


def test_the_command_and_a_file_show_the_note(
    desk: Desk, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    desk.apps.one_window = [NOTES]
    file = tmp_path / "list.yaml"
    file.write_text(write_actions([OpenAction(app="Notes")]), encoding="utf-8")

    assert main(["app", "open", "Notes"], desk.mouse, apps=desk.apps) == 0
    assert main(["run", str(file)], desk.mouse, apps=desk.apps) == 0

    shown = f"Opened Notes. {ONE_WINDOW}\n"
    assert capsys.readouterr().out == f"{shown}1. {shown}"


def test_the_saved_limit_is_used_until_an_option_beats_it(
    desk: Desk, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    desk.apps.opens_after = None
    file = tmp_path / "list.yaml"
    file.write_text(write_actions([OpenAction(app="Notes")]), encoding="utf-8")
    assert main(["settings", "set", "apps.open_timeout_s", "7"]) == 0

    for command, limit in [
        (["app", "open", "Notes"], 7),
        (["run", str(file)], 7),
        (["app", "open", "Notes", "--timeout", "3"], 3),
    ]:
        assert main(command, desk.mouse, apps=desk.apps) == 1
        assert f"within {limit} seconds" in capsys.readouterr().err


def test_the_setting_is_saved_shown_and_reset(capsys: pytest.CaptureFixture[str]) -> None:
    def shown() -> Sequence[str]:
        capsys.readouterr()
        main(["settings", "show"])
        lines = capsys.readouterr().out.splitlines()
        return next(line.split() for line in lines if line.startswith("apps.open_timeout_s"))

    assert shown() == ["apps.open_timeout_s", "30", "default"]
    main(["settings", "set", "apps.open_timeout_s", "45"])
    assert shown() == ["apps.open_timeout_s", "45", "saved"]
    assert load_apps_settings() == AppsSettings(open_timeout_s=45)
    main(["settings", "reset"])
    assert shown() == ["apps.open_timeout_s", "30", "default"]
    assert main(["settings", "set", "apps.open_timeout_s", "0"]) == 1


def test_a_check_opens_nothing(desk: Desk, tmp_path: Path) -> None:
    file = tmp_path / "list.yaml"
    file.write_text(write_actions([OpenAction(app="Notes")]), encoding="utf-8")

    assert main(["run", str(file), "--check"], desk.mouse, apps=desk.apps) == 0
    assert len(desk.apps.open) == 2


def test_a_point_can_count_from_the_new_window_and_a_close_closes_it(desk: Desk) -> None:
    new = desk.apps.opens = FakeWindow(NOTES, "New - Notes", area=Area(100, 200, 900, 800))
    click = ClickAction(from_="window", x=30, y=40, duration_s=0)

    results = desk.run(OpenAction(app="notes"), click, CloseAction(), OpenAction(app="notes"))

    assert [result.error for result in results] == [None] * 4
    assert results[1].end == Point(130, 240)
    assert not new.showing and desk.notes.showing
