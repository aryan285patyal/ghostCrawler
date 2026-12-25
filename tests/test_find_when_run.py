"""Actions that say what to go to, which is found when they run."""

import threading
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError

from ghostcrawler import (
    Action,
    ActionError,
    Area,
    ClickAction,
    FakeMouseBackend,
    FakeScreen,
    HoldAction,
    ModelSettings,
    MouseStopped,
    MoveAction,
    Point,
    perform,
    perform_all,
    target_finder,
)
from ghostcrawler.action_file import ActionFileError, read_actions, write_actions
from ghostcrawler.cli import main
from test_find import LEFT, PRIMARY, FakeModel, model, screen

__all__ = ["model", "screen"]  # Fixtures.


def on_two_monitors() -> FakeMouseBackend:
    return FakeMouseBackend(monitors=[PRIMARY, LEFT])


def test_a_click_goes_to_what_it_names(model: FakeModel, screen: FakeScreen) -> None:
    model.positions["the Search button"] = "[250, 500]"
    mouse = on_two_monitors()
    click = ClickAction(find="the Search button", monitor=2, duration_s=0)

    result = perform(click, mouse, finder=target_finder(model.settings.model, screen))

    assert result.ok
    assert result.end == Point(-600, 300)
    assert mouse.position() == Point(-600, 300)
    assert [call for call in mouse.calls if call[0] in ("press", "release")] == [
        ("press", "left"),
        ("release", "left"),
    ]


def test_a_move_goes_to_what_it_names_on_the_primary_monitor() -> None:
    asked = []

    def finder(description: str, monitor: int | None) -> Point:
        asked.append((description, monitor))
        return Point(300, 200)

    mouse = on_two_monitors()

    assert perform(MoveAction(find="the slider", duration_s=0), mouse, finder=finder).ok

    assert asked == [("the slider", None)]
    assert mouse.position() == Point(300, 200)


def test_it_looks_after_the_actions_before_it_and_after_its_own_wait() -> None:
    mouse = on_two_monitors()
    seen: list[list[str]] = []

    def finder(_: str, __: int | None) -> Point:
        seen.append([name for name, _ in mouse.calls if name in ("press", "wait")])
        return Point(5, 5)

    actions = [
        ClickAction(x=1, y=1, duration_s=0, click_hold_s=0),
        ClickAction(find="the menu item", duration_s=0, wait_before_s=2),
    ]

    assert all(result.ok for result in perform_all(actions, mouse, finder=finder))
    [before] = seen
    assert before.count("press") == 1
    assert before[-1] == "wait"


@pytest.mark.parametrize("rejecting", ["position", "very center", "dot"])
def test_nothing_is_pressed_if_it_is_not_found_or_not_confirmed(
    model: FakeModel, screen: FakeScreen, rejecting: str
) -> None:
    model.positions["the Search button"] = "[500, 500]"
    if rejecting == "position":
        model.positions["the Search button"] = "not found"
    else:
        model.checks[rejecting] = "no"
    mouse = on_two_monitors()
    actions = [ClickAction(find="the Search button"), ClickAction(x=1, y=1)]

    results = list(
        perform_all(actions, mouse, finder=target_finder(model.settings.model, screen))
    )

    [result] = results
    assert not result.ok
    assert result.error and "Did not find the Search button" in result.error
    assert mouse.calls == []


def test_a_model_that_cannot_be_reached_fails_the_action(screen: FakeScreen) -> None:
    nowhere = ModelSettings(address="http://127.0.0.1:1/v1", timeout_s=5)

    result = perform(
        ClickAction(find="x"), on_two_monitors(), finder=target_finder(nowhere, screen)
    )

    assert result.error and "could not be reached" in result.error


def test_a_found_place_off_every_monitor_is_refused() -> None:
    mouse = on_two_monitors()

    result = perform(ClickAction(find="x"), mouse, finder=lambda *_: Point(9999, 0))

    assert result.error and "not on any monitor" in result.error
    assert mouse.calls == []


def test_esc_stops_it_while_it_is_still_looking() -> None:
    looking, give_answer = threading.Event(), threading.Event()

    class EscMouse(FakeMouseBackend):
        def escape_pressed(self) -> bool:
            return looking.is_set()

    def slow_finder(_: str, __: int | None) -> Point:
        looking.set()
        give_answer.wait(10)
        return Point(5, 5)

    mouse = EscMouse()
    try:
        with pytest.raises(MouseStopped, match="Esc"):
            perform(ClickAction(find="x"), mouse, finder=slow_finder)
        assert not give_answer.is_set()  # It did not wait for the answer.
    finally:
        give_answer.set()
    assert mouse.calls == []


def test_the_time_spent_looking_is_not_counted_as_the_action() -> None:
    def slow_finder(_: str, __: int | None) -> Point:
        threading.Event().wait(0.3)
        return Point(5, 5)

    result = perform(
        ClickAction(find="x", duration_s=0, click_hold_s=0),
        FakeMouseBackend(),
        finder=slow_finder,
    )

    assert result.looked_s >= 0.3
    assert result.duration_s < 0.2


@pytest.mark.parametrize("kind", [MoveAction, ClickAction])
@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"find": "x", "x": 1, "y": 2}, "find takes the place of x and y"),
        ({"find": "x", "y": 2}, "find takes the place of x and y"),
        ({"x": 1, "y": 2, "monitor": 2}, "monitor is only for find"),
        ({"x": 1}, "x and y must be given together"),
        ({"find": " "}, "say what to find"),
        ({"find": "x", "monitor": 0}, "greater than or equal to 1"),
    ],
)
def test_mistakes_are_refused(
    kind: type[MoveAction | ClickAction], fields: dict[str, object], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        kind.model_validate(fields)


def test_a_move_must_go_somewhere() -> None:
    with pytest.raises(ValidationError, match="needs x and y, or find"):
        MoveAction()


def test_an_action_file_can_name_things_and_be_written_again() -> None:
    actions = read_actions('actions: [{type: click, find: "the Search button", monitor: 2}]')

    assert actions == [ClickAction(find="the Search button", monitor=2)]
    assert read_actions(write_actions(actions)) == actions
    assert 'find: "the Search button"' in write_actions(actions)
    with pytest.raises(ActionFileError, match="Action 1: find takes the place of x and y"):
        read_actions("actions: [{type: click, find: a, x: 1, y: 2}]")


def test_the_run_command_finds_and_clicks(
    model: FakeModel, screen: FakeScreen, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    model.positions["the Search button"] = "[500, 500]"
    file = tmp_path / "actions.yaml"
    file.write_text('actions: [{type: click, find: "the Search button", duration_s: 0}]')
    mouse = on_two_monitors()

    code = main(["run", str(file), "--address", model.address, "--model", "fake"], mouse, screen)

    assert code == 0
    assert capsys.readouterr().out == "1. Clicked left at (500, 250), on the Search button\n"
    assert ("press", "left") in mouse.calls


def test_checking_a_file_lists_what_will_be_looked_for(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    class NoScreen(FakeScreen):
        def grab(self, area: Area) -> Image.Image:
            raise AssertionError("a screenshot was taken")

    file = tmp_path / "actions.yaml"
    file.write_text(
        'actions: [{type: move, x: 1, y: 1}, {type: click, find: "the Search button", monitor: 2}]'
    )
    mouse = on_two_monitors()

    unused = NoScreen(Image.new("RGB", (9, 9)))
    code = main(["run", str(file), "--check", "--address", "http://127.0.0.1:1/v1"], mouse, unused)

    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "Action 2 will look for the Search button on monitor 2",
        "No mistakes found in 2 Actions",
    ]


def test_a_monitor_that_is_not_there_is_refused_before_anything_moves() -> None:
    mouse = on_two_monitors()
    actions: list[Action] = [
        ClickAction(x=1, y=1),
        HoldAction(hold_s=0),
        ClickAction(find="x", monitor=3),
    ]

    with pytest.raises(ActionError, match="Action 3: monitor: There is no monitor 3"):
        list(perform_all(actions, mouse, finder=lambda *_: Point(5, 5)))

    assert mouse.calls == []


def test_the_run_command_refuses_a_remote_model_before_anything_moves(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "actions.yaml"
    file.write_text("actions: [{type: move, x: 1, y: 1, duration_s: 0}, {type: click, find: x}]")
    mouse = on_two_monitors()

    assert main(["run", str(file), "--address", "http://example.com/v1"], mouse) == 1
    assert "not on this PC" in capsys.readouterr().err
    assert mouse.calls == []


@pytest.mark.parametrize("action", [ClickAction(find="x"), MoveAction(find="x", hold="left")])
def test_moving_the_mouse_by_hand_stops_even_the_first_look(action: Action) -> None:
    mouse = FakeMouseBackend()

    def pushed_meanwhile(_: str, __: int | None) -> Point:
        mouse.move_to(Point(900, 700))
        threading.Event().wait(0.1)
        return Point(5, 5)

    with pytest.raises(MouseStopped, match="by hand"):
        perform(action, mouse, finder=pushed_meanwhile)

    assert [name for name, _ in mouse.calls] == ["move"]  # Only the one by hand.


def test_a_position_is_not_used_if_the_monitors_changed_meanwhile() -> None:
    monitors = [PRIMARY, LEFT]

    class ChangingMouse(FakeMouseBackend):
        def monitors(self) -> list[Area]:
            return list(monitors)

    def unplugged_meanwhile(_: str, __: int | None) -> Point:
        monitors[1] = Area(-700, 0, 0, 600)
        return Point(-600, 300)

    mouse = ChangingMouse()
    result = perform(ClickAction(find="x", monitor=2), mouse, finder=unplugged_meanwhile)

    assert result.error == "The monitors changed while looking for x. Try again"
    assert mouse.calls == []


@pytest.mark.parametrize("blank", ["{type: click, find: }", '{"type": "click", "find": null}'])
def test_a_find_left_blank_in_a_file_is_not_a_click_where_the_pointer_is(blank: str) -> None:
    with pytest.raises(ActionFileError, match="^Action 2: find: say what to find$"):
        read_actions("actions: [{type: hold, hold_s: 1}, " + blank + "]")


def test_a_finder_that_breaks_fails_the_action() -> None:
    def broken(_: str, __: int | None) -> Point:
        raise ValueError("unexpected")

    result = perform(ClickAction(find="x"), FakeMouseBackend(), finder=broken)

    assert result.error == "Could not look for x: ValueError: unexpected"
