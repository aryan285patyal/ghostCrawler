"""Giving the window of an Open or Switch a size."""

from collections.abc import Sequence

import pytest

from ghostcrawler import (
    Action,
    ActionResult,
    App,
    Area,
    ClickAction,
    FakeAppsBackend,
    FakeMouseBackend,
    FakeWindow,
    MouseStopped,
    OpenAction,
    SwitchAction,
    WindowSize,
    perform_all,
    write_actions,
)
from ghostcrawler.action_file import ActionFileError, read_actions
from ghostcrawler.cli import main

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")


class Desk:
    """A PC with a fake for everything, and one window with notes."""

    def __init__(self) -> None:
        self.mouse = FakeMouseBackend()
        self.notes = FakeWindow(NOTES, "Shopping list")
        self.apps = FakeAppsBackend([NOTES], [self.notes])

    def run(self, *actions: Action) -> Sequence[ActionResult]:
        return list(perform_all(actions, self.mouse, apps=self.apps))


@pytest.fixture
def desk() -> Desk:
    return Desk()


@pytest.mark.parametrize(
    "action",
    [OpenAction(app="Notes", size="maximised"), SwitchAction(app="Notes", size="maximised")],
)
def test_the_window_is_maximised(desk: Desk, action: Action) -> None:
    [result] = desk.run(action)

    assert result.error is None
    assert desk.apps.front and desk.apps.front.maximised


@pytest.mark.parametrize("maximised", [False, True])
@pytest.mark.parametrize("kind", [OpenAction, SwitchAction])
def test_the_window_gets_a_width_and_height_and_keeps_its_corner(
    desk: Desk, kind: type[OpenAction | SwitchAction], maximised: bool
) -> None:
    window = FakeWindow(NOTES, "New", area=Area(-500, 40, 400, 700), sized_after=3)
    if kind is OpenAction:
        desk.apps.opens = window
    else:
        desk.apps.open[:] = [window]
    window.maximised = maximised

    [result] = desk.run(kind(app="Notes", size=WindowSize(width=1280, height=800)))

    assert result.error is None
    assert not window.maximised
    assert window.area == Area(-500, 40, 780, 840)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        # Cut off at the bottom, at the right, and at the left and top.
        (Area(100, 700, 900, 1000), Area(100, 240, 1380, 1040)),
        (Area(1500, 40, 2300, 640), Area(640, 40, 1920, 840)),
        (Area(-100, -60, 700, 540), Area(0, 0, 1280, 800)),
        # It has the size already.
        (Area(-600, 700, 680, 1500), Area(0, 240, 1280, 1040)),
    ],
)
def test_the_whole_window_can_be_seen_once_it_has_its_size(
    desk: Desk, before: Area, after: Area
) -> None:
    desk.apps.monitor_room = Area(0, 0, 1920, 1040)
    desk.notes.area = before

    [result] = desk.run(SwitchAction(app="Notes", size=WindowSize(width=1280, height=800)))

    assert result.error is None
    assert desk.notes.area == after


def test_a_size_larger_than_the_monitor_keeps_the_title_bar_on_it(desk: Desk) -> None:
    desk.apps.monitor_room = Area(0, 40, 1920, 1080)
    desk.notes.area = Area(300, 300, 900, 900)

    [result] = desk.run(SwitchAction(app="Notes", size=WindowSize(width=2500, height=1400)))

    assert result.error is None
    assert desk.notes.area == Area(0, 40, 2500, 1440)


def test_a_minimised_window_that_was_maximised_gets_the_size_too(desk: Desk) -> None:
    desk.notes.minimised = desk.notes.maximised = True

    [result] = desk.run(SwitchAction(app="Notes", size=WindowSize(width=1280, height=800)))

    assert result.error is None
    assert not desk.notes.maximised and desk.notes.area == Area(0, 0, 1280, 800)


def test_an_app_that_allows_one_window_has_it_sized(desk: Desk) -> None:
    desk.apps.one_window = [NOTES]

    [result] = desk.run(OpenAction(app="Notes", size="maximised"))

    assert result.ok and result.note
    assert desk.notes.maximised


@pytest.mark.parametrize("maximised", [False, True])
def test_without_a_size_the_window_stays_as_it_is(desk: Desk, maximised: bool) -> None:
    desk.notes.maximised = maximised

    [result] = desk.run(SwitchAction(app="Notes"))

    assert result.ok
    assert (desk.notes.maximised, desk.notes.area) == (maximised, Area(0, 0, 1920, 1080))


def test_a_size_that_is_not_reached_fails_with_the_real_one(desk: Desk) -> None:
    desk.notes.smallest = (640, 480)
    size = WindowSize(width=300, height=800)

    results = desk.run(SwitchAction(app="Notes", size=size), ClickAction(x=5, y=5))

    [result] = results  # The Click is not carried out.
    assert not result.ok
    assert result.error == (
        'The window "Shopping list" did not become 300 by 800 pixels. It is 640 by 800 pixels. '
        "Its App or the scaling of the screen may not allow the size asked for"
    )


def test_a_window_that_cannot_be_maximised_fails_with_its_size(desk: Desk) -> None:
    desk.notes.can_maximise = False
    desk.notes.area = Area(10, 10, 410, 310)

    [result] = desk.run(SwitchAction(app="Notes", size="maximised"))

    assert "did not become maximised. It is 400 by 300 pixels" in (result.error or "")


def test_a_stop_ends_the_wait_for_the_size(desk: Desk) -> None:
    class Impatient(FakeMouseBackend):
        def escape_pressed(self) -> bool:
            return ("wait", 0.01) in self.calls

    desk.mouse = Impatient()
    desk.notes.sized_after = 50

    with pytest.raises(MouseStopped, match="Esc"):
        desk.run(SwitchAction(app="Notes", size=WindowSize(width=1280, height=800)))


# Files and the command line


def test_a_file_keeps_either_form() -> None:
    text = """\
actions:
  - type: open
    app: Notes
    size: maximised
  - type: switch
    app: Notes
    size:
      width: 1280
      height: 800
"""
    actions: list[Action] = [
        OpenAction(app="Notes", size="maximised"),
        SwitchAction(app="Notes", size=WindowSize(width=1280, height=800)),
    ]

    assert read_actions(text) == actions
    assert write_actions(actions) == text


WRONG_SIZE = (
    "must be maximised, or a width and a height, each a whole number of pixels from 1 to 32767"
)


@pytest.mark.parametrize("kind", ["open", "switch"])
@pytest.mark.parametrize(
    "size",
    [
        "big",
        "5",
        "true",
        "[1280, 800]",
        "{width: 1280}",
        "{width: 0, height: 800}",
        "{width: 1280.5, height: 800}",
        "{width: 1280, height: 99999}",
        "{width: 1280, height: 800, x: 1}",
    ],
)
def test_what_is_no_size_is_refused_before_the_run(kind: str, size: str) -> None:
    with pytest.raises(ActionFileError) as refused:
        read_actions(f"actions: [{{type: {kind}, app: Notes, size: {size}}}]")

    assert str(refused.value) == f"Action 1: size: {WRONG_SIZE}"


@pytest.mark.parametrize("command", ["open", "switch"])
def test_the_commands_take_either_form(desk: Desk, command: str) -> None:
    def run(size: str) -> int:
        return main(["app", command, "Notes", "--size", size], desk.mouse, apps=desk.apps)

    assert run("maximised") == 0
    assert desk.apps.front and desk.apps.front.maximised
    if command == "open":  # The next one is then the only window that could fit.
        desk.apps.one_window = [NOTES]
    assert run("1280x800") == 0
    assert not desk.apps.front.maximised
    assert (desk.apps.front.area.width, desk.apps.front.area.height) == (1280, 800)


@pytest.mark.parametrize("size", ["big", "1280", "1280x", "0x800", "1280x800x5", "-5x800", "1_0x9"])
def test_the_commands_refuse_what_is_no_size(
    desk: Desk, size: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as ended:
        main(["app", "switch", "Notes", f"--size={size}"], desk.mouse, apps=desk.apps)

    assert ended.value.code == 2
    assert "argument --size: must be maximised, or a width and height" in capsys.readouterr().err
    assert desk.notes.area == Area(0, 0, 1920, 1080)
