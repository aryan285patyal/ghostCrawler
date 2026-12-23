import pytest
from pydantic import ValidationError

from ghostcrawler import (
    ClickAction,
    FakeMouseBackend,
    MouseSettings,
    MoveAction,
    Point,
    perform,
)
from ghostcrawler.settings import Button
from ghostcrawler.backend import StopCheck


def test_click_presses_waits_and_releases_where_the_pointer_is() -> None:
    mouse = FakeMouseBackend(start=Point(300, 200))

    result = perform(ClickAction(), mouse)

    assert result.ok
    assert result.start == result.end == Point(300, 200)
    assert mouse.calls == [("press", "left"), ("wait", 0.08), ("release", "left")]


def test_click_uses_the_chosen_button_and_hold() -> None:
    mouse = FakeMouseBackend()

    perform(ClickAction(button="right", click_hold_s=0.2), mouse)
    perform(ClickAction(), mouse, MouseSettings(click_hold_s=0.5))

    assert mouse.calls == [
        ("press", "right"),
        ("wait", 0.2),
        ("release", "right"),
        ("press", "left"),
        ("wait", 0.5),
        ("release", "left"),
    ]


def test_click_at_a_point_moves_there_like_a_move_and_then_clicks() -> None:
    clicked, moved = FakeMouseBackend(), FakeMouseBackend()

    result = perform(ClickAction(x=800, y=400, duration_s=0), clicked)
    perform(MoveAction(x=800, y=400, duration_s=0), moved)

    assert result.end == Point(800, 400)
    assert clicked.calls[:-3] == moved.calls
    assert clicked.calls[-4:] == [
        ("move", Point(800, 400)),
        ("press", "left"),
        ("wait", 0.08),
        ("release", "left"),
    ]


def test_click_glides_with_the_move_settings() -> None:
    mouse = FakeMouseBackend()

    result = perform(ClickAction(x=800, y=400), mouse, MouseSettings(duration_s=0.2))

    assert result.duration_s >= 0.2
    assert len(mouse.moves) > 5


def test_nothing_is_clicked_if_the_pointer_does_not_arrive() -> None:
    class StuckMouse(FakeMouseBackend):
        def position(self) -> Point:
            return Point(5, 5)

    for target, mouse in [((800, 400), StuckMouse()), ((99_999, 400), FakeMouseBackend())]:
        result = perform(ClickAction(x=target[0], y=target[1], duration_s=0), mouse)

        assert not result.ok
        assert [call for call in mouse.calls if call[0] != "move"] == []


@pytest.mark.parametrize("problem", [KeyboardInterrupt(), OSError("lost the desktop")])
def test_the_button_is_released_if_the_click_is_interrupted(problem: BaseException) -> None:
    class InterruptedMouse(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            raise problem

    mouse = InterruptedMouse()

    if isinstance(problem, KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            perform(ClickAction(), mouse)
    else:
        assert perform(ClickAction(), mouse).error == "lost the desktop"

    assert mouse.calls == [("press", "left"), ("release", "left")]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"x": 5}, "x and y must be given together"),
        ({"y": 5}, "x and y must be given together"),
        ({"button": "middle"}, "'left' or 'right'"),
        ({"click_hold_s": -1}, "greater than or equal to 0"),
    ],
)
def test_impossible_clicks_are_refused(fields: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        ClickAction.model_validate(fields)


def test_the_button_is_released_if_interrupted_just_after_the_press() -> None:
    class InterruptedMouse(FakeMouseBackend):
        def press(self, button: Button) -> None:
            super().press(button)
            raise KeyboardInterrupt

    mouse = InterruptedMouse()

    with pytest.raises(KeyboardInterrupt):
        perform(ClickAction(), mouse)

    assert mouse.calls == [("press", "left"), ("release", "left")]


def test_a_failed_release_says_the_button_may_still_be_pressed() -> None:
    class StuckButton(FakeMouseBackend):
        def release(self, button: Button) -> None:
            raise OSError("input refused")

    result = perform(ClickAction(button="right"), StuckButton())

    assert result.error == "The right button may still be pressed: input refused"
