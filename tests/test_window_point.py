"""Points that are measured from the Working window."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from ghostcrawler import (
    Action,
    ActionError,
    ActionResult,
    App,
    Area,
    ClickAction,
    FakeAppsBackend,
    FakeMouseBackend,
    FakeWindow,
    MoveAction,
    Point,
    SwitchAction,
    perform,
    perform_all,
    write_actions,
)
from ghostcrawler.action_file import ActionFileError, read_actions
from ghostcrawler.apps import AppWindow
from ghostcrawler.backend import StopCheck
from ghostcrawler.cli import main

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
PRIMARY = Area(0, 0, 1920, 1080)
LEFT = Area(-1280, -200, 0, 824)
SWITCH = SwitchAction(app="Notes")
CLICK = ClickAction(from_="window", x=30, y=40, duration_s=0)


class Desk:
    """A PC with two monitors, one of them left of and above the primary one."""

    def __init__(self) -> None:
        self.mouse = FakeMouseBackend(monitors=[PRIMARY, LEFT])
        self.notes = FakeWindow(NOTES, "Shopping list", area=Area(100, 200, 900, 800))
        self.apps = FakeAppsBackend([NOTES], [self.notes])

    def run(self, *actions: Action) -> list[ActionResult]:
        return list(perform_all(actions, self.mouse, apps=self.apps))


@pytest.fixture
def desk() -> Desk:
    return Desk()


@pytest.mark.parametrize(
    ("moved_to", "spot"),
    [
        (Area(500, 300, 1300, 900), Point(530, 340)),
        (Area(-1200, -150, -400, 450), Point(-1170, -110)),
    ],
)
def test_the_same_action_hits_the_same_spot_after_the_window_has_moved(
    desk: Desk, moved_to: Area, spot: Point
) -> None:
    results = perform_all([SWITCH, CLICK, CLICK], desk.mouse, apps=desk.apps)
    next(results)

    before = next(results)
    desk.notes.area = moved_to
    after = next(results)

    assert (before.error, before.end) == (None, Point(130, 240))
    assert (after.error, after.end) == (None, spot)
    assert desk.mouse.calls[-3:] == [("press", "left"), ("wait", 0.08), ("release", "left")]
    assert desk.mouse.position() == spot


@pytest.mark.parametrize(
    ("x", "y"), [(800, 0), (0, 600), (-1, 0), (0, -1)], ids=["right", "below", "left", "above"]
)
@pytest.mark.parametrize("hold", [None, "left"])
def test_a_point_just_outside_the_window_is_refused_and_nothing_moves(
    desk: Desk, x: int, y: int, hold: str | None
) -> None:
    action = MoveAction.model_validate(
        {"from": "window", "x": x, "y": y, "hold": hold, "duration_s": 0.0}
    )

    _, result = desk.run(SWITCH, action, CLICK)

    assert result.error == (
        f'({x}, {y}) is outside the window "Shopping list", which is 800 by 600 pixels'
    )
    assert desk.mouse.calls == []


@pytest.mark.parametrize(
    ("x", "y", "spot"), [(0, 0, Point(100, 200)), (799, 599, Point(899, 799))]
)
def test_the_corners_of_the_window_are_in_it(desk: Desk, x: int, y: int, spot: Point) -> None:
    _, result = desk.run(SWITCH, MoveAction(from_="window", x=x, y=y, duration_s=0))

    assert (result.error, result.end) == (None, spot)


def test_a_point_in_a_part_of_the_window_that_no_monitor_shows_is_refused(desk: Desk) -> None:
    desk.notes.area = Area(1900, 200, 2700, 800)

    _, result = desk.run(SWITCH, CLICK)

    assert (result.error or "").startswith("(1930, 240) is not on any monitor")
    assert desk.mouse.calls == []


def test_the_point_is_worked_out_after_the_wait_before_it(desk: Desk) -> None:
    class Moving(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            super().wait(seconds, check)
            desk.notes.area = Area(300, 300, 1100, 900)

    desk.mouse = Moving()

    _, result = desk.run(SWITCH, CLICK.model_copy(update={"wait_before_s": 1.0}))

    assert result.end == Point(330, 340)


def test_windows_may_not_say_where_the_window_is(desk: Desk) -> None:
    class Refusing(FakeAppsBackend):
        def visible_area(self, window: AppWindow) -> Area:
            raise OSError("Windows refused")

    desk.apps = Refusing([NOTES], [desk.notes])

    _, result = desk.run(SWITCH, CLICK)

    assert result.error == "Windows refused"
    assert desk.mouse.calls == []


def test_without_a_switch_before_it_nothing_starts(desk: Desk) -> None:
    move = MoveAction(x=1, y=1, duration_s=0)

    with pytest.raises(ActionError, match="^Action 2: from: No Open or Switch comes before it$"):
        desk.run(move, CLICK, SWITCH)

    assert desk.mouse.calls == []


def test_an_action_alone_has_no_window_to_measure_from(desk: Desk) -> None:
    result = perform(CLICK, desk.mouse, apps=desk.apps)

    assert result.error == "There is no Working window to measure from"
    assert desk.mouse.calls == []


def test_a_point_on_the_desktop_still_counts_from_the_desktop(desk: Desk) -> None:
    _, result = desk.run(SWITCH, ClickAction(x=5, y=6, duration_s=0))

    assert result.end == Point(5, 6)


# The Action format


def test_writing_and_reading_a_file_back_keeps_from() -> None:
    actions: list[Action] = [
        SWITCH,
        ClickAction(x=640, y=320, from_="window", seed=1),
        MoveAction(x=1, y=2, from_=None),
        MoveAction(x=1, y=2),
    ]

    text = write_actions(actions)
    read = read_actions(text)

    assert "  - type: click\n    from: window\n    x: 640\n    y: 320\n    seed: 1\n" in text
    assert "from_" not in text
    assert read == actions
    assert [each.model_fields_set for each in read[1:]] == [
        {"type", "from_", "x", "y", "seed"},
        {"type", "from_", "x", "y"},
        {"type", "x", "y"},
    ]


def in_file(fields: str) -> str:
    return f"actions:\n  - {{type: switch, app: Notes}}\n  - {{type: {fields}}}\n"


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ("click, from: window", "from needs x and y"),
        ("move, from: window", "from needs x and y"),
        ("click, from: window, x: 1", "x and y must be given together"),
        (
            'click, from: window, find: "the button"',
            "from is only for x and y, because find gives a place on the desktop",
        ),
        ("click, from: screen, x: 1, y: 2", "from: Input should be 'window'"),
        ("click, from_: window, x: 1, y: 2", "from_: Extra inputs are not permitted"),
        ("hold, from: window, hold_s: 1", "from: Extra inputs are not permitted"),
    ],
)
def test_a_mistake_with_from_is_explained(fields: str, reason: str) -> None:
    with pytest.raises(ActionFileError) as refused:
        read_actions(in_file(fields))

    assert str(refused.value) == f"Action 2: {reason}"


def test_a_point_in_a_window_may_have_a_find_that_is_null() -> None:
    [_, click] = read_actions(in_file("click, find: null, from: window, x: 30, y: 40"))

    assert click == ClickAction(from_="window", x=30, y=40)


def test_python_is_told_of_the_same_mistakes() -> None:
    with pytest.raises(ValidationError, match="from needs x and y"):
        ClickAction(from_="window")


# The command line


def test_a_file_runs_and_gives_the_place_on_the_desktop(
    desk: Desk, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "list.yaml"
    file.write_text(write_actions([SWITCH, CLICK]), encoding="utf-8")

    assert main(["run", str(file), "--check"], desk.mouse, apps=desk.apps) == 0
    assert desk.mouse.calls == []
    capsys.readouterr()
    assert main(["run", str(file)], desk.mouse, apps=desk.apps) == 0
    assert capsys.readouterr().out == "1. Switched to Notes\n2. Clicked left at (130, 240)\n"


@pytest.mark.parametrize("options", [[], ["--check"]])
def test_a_file_without_a_switch_is_refused(
    desk: Desk, tmp_path: Path, capsys: pytest.CaptureFixture[str], options: list[str]
) -> None:
    file = tmp_path / "list.yaml"
    file.write_text(write_actions([CLICK]), encoding="utf-8")

    assert main(["run", str(file), *options], desk.mouse, apps=desk.apps) == 1

    assert capsys.readouterr().err == "Error: Action 1: from: No Open or Switch comes before it\n"
    assert desk.mouse.calls == []


@pytest.mark.parametrize("command", ["move", "click"])
def test_one_command_cannot_measure_from_a_window(desk: Desk, command: str) -> None:
    with pytest.raises(SystemExit):
        main(["mouse", command, "1", "2", "--from", "window"], desk.mouse)
