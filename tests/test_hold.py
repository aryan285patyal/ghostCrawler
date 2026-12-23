import pytest
from pydantic import ValidationError

from ghostcrawler import (
    Action,
    ClickAction,
    FakeMouseBackend,
    HoldAction,
    MouseSettings,
    MoveAction,
    Point,
    perform,
    press,
    release,
)
from ghostcrawler.settings import Button
from ghostcrawler.backend import StopCheck

MOVE_HOLDING_LEFT = MoveAction(x=800, y=400, duration_s=0.05, hold="left")


@pytest.mark.parametrize("button", ["left", "right"])
def test_hold_keeps_the_button_down_where_the_pointer_is(button: Button) -> None:
    mouse = FakeMouseBackend(start=Point(300, 200))

    result = perform(HoldAction(button=button, hold_s=2), mouse)

    assert result.ok
    assert result.start == result.end == Point(300, 200)
    assert mouse.calls == [("press", button), ("wait", 2), ("release", button)]


@pytest.mark.parametrize("button", ["left", "right"])
def test_move_with_a_hold_presses_first_and_releases_on_the_target(button: Button) -> None:
    mouse = FakeMouseBackend()

    result = perform(MOVE_HOLDING_LEFT.model_copy(update={"hold": button}), mouse)

    assert result.end == Point(800, 400)
    assert mouse.calls[0] == ("press", button)
    assert mouse.calls[-2:] == [("move", Point(800, 400)), ("release", button)]
    assert {name for name, _ in mouse.calls[1:-1]} == {"move"}
    assert len(mouse.moves) > 2


def test_holding_does_not_change_the_route() -> None:
    held, free = FakeMouseBackend(), FakeMouseBackend()
    settings = MouseSettings(duration_s=0)

    perform(MoveAction(x=800, y=400, hold="left"), held, settings)
    perform(MoveAction(x=800, y=400), free, settings)

    assert held.moves == free.moves


@pytest.mark.parametrize("problem", [KeyboardInterrupt(), OSError("lost the desktop")])
@pytest.mark.parametrize("action", [MOVE_HOLDING_LEFT, HoldAction(hold_s=2)])
def test_the_button_is_released_if_a_hold_is_interrupted(
    action: Action, problem: BaseException
) -> None:
    class InterruptedMouse(FakeMouseBackend):
        def move_to(self, target: Point) -> None:
            super().move_to(target)
            if len(self.moves) == 2:
                raise problem

        def wait(self, seconds: float, check: StopCheck) -> None:
            raise problem

    mouse = InterruptedMouse()

    if isinstance(problem, KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            perform(action, mouse)
    else:
        assert perform(action, mouse).error == "lost the desktop"

    assert mouse.calls[0] == ("press", "left")
    assert mouse.calls[-1] == ("release", "left")


def test_the_button_is_released_if_the_pointer_does_not_arrive() -> None:
    class StuckMouse(FakeMouseBackend):
        def position(self) -> Point:
            return Point(5, 5)

    mouse = StuckMouse()

    assert not perform(MOVE_HOLDING_LEFT, mouse).ok
    assert mouse.calls[-1] == ("release", "left")


def test_nothing_is_pressed_if_the_target_is_on_no_monitor() -> None:
    mouse = FakeMouseBackend()

    assert not perform(MoveAction(x=99_999, y=400, hold="left"), mouse).ok
    assert mouse.calls == []


def test_press_and_release_on_their_own() -> None:
    mouse = FakeMouseBackend()

    press("right", mouse)
    release("right", mouse)

    assert mouse.calls == [("press", "right"), ("release", "right")]


@pytest.mark.parametrize("fields", [{}, {"hold_s": -1}, {"hold_s": 1, "button": "middle"}])
def test_impossible_holds_are_refused(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        HoldAction.model_validate(fields)


def test_a_second_ctrl_c_during_the_release_still_releases() -> None:
    class ImpatientUser(FakeMouseBackend):
        interrupted = False

        def release(self, button: Button) -> None:
            if not self.interrupted:
                self.interrupted = True
                raise KeyboardInterrupt
            super().release(button)

    mouse = ImpatientUser()

    with pytest.raises(KeyboardInterrupt):
        perform(HoldAction(hold_s=2), mouse)

    assert mouse.calls[-1] == ("release", "left")


def test_a_finished_click_succeeds_even_if_the_pointer_cannot_be_read_again() -> None:
    class ReadableOnce(FakeMouseBackend):
        reads = 0

        def position(self) -> Point:
            self.reads += 1
            if self.reads > 1:
                raise OSError("cannot read the pointer")
            return super().position()

    assert perform(ClickAction(), ReadableOnce()).ok
