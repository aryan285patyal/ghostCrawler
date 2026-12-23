import time

import pytest
from pydantic import ValidationError

from ghostcrawler import (
    Action,
    ActionResult,
    Area,
    ClickAction,
    FakeMouseBackend,
    HoldAction,
    MouseSettings,
    MoveAction,
    Point,
    perform,
    perform_all,
)
from ghostcrawler.backend import StopCheck

WAITS = {"wait_before_s": 2.0, "wait_after_s": 1.0}
MOVE = MoveAction(x=8, y=9, duration_s=0)


class SleepingMouse(FakeMouseBackend):
    def wait(self, seconds: float, check: StopCheck) -> None:
        super().wait(seconds, check)
        time.sleep(seconds)


@pytest.mark.parametrize(
    "action",
    [
        MOVE,
        MOVE.model_copy(update={"hold": "left"}),
        ClickAction(),
        ClickAction(x=8, y=9, duration_s=0),
        HoldAction(hold_s=3),
    ],
)
def test_waits_come_before_and_after_the_whole_action(action: Action) -> None:
    plain, waiting = FakeMouseBackend(), FakeMouseBackend()

    perform(action, plain)
    perform(action.model_copy(update=WAITS), waiting)

    assert waiting.calls == [("wait", 2), *plain.calls, ("wait", 1)]


def test_waits_come_from_the_settings_when_left_out() -> None:
    mouse = FakeMouseBackend()
    settings = MouseSettings(wait_before_s=2, wait_after_s=1)

    perform(HoldAction(hold_s=3, wait_after_s=0), mouse, settings)

    assert mouse.calls == [("wait", 2), ("press", "left"), ("wait", 3), ("release", "left")]


def test_waits_between_actions_add_together() -> None:
    mouse = FakeMouseBackend()
    actions = [ClickAction(wait_after_s=1), ClickAction(wait_before_s=2)]

    list(perform_all(actions, mouse))

    assert mouse.calls[3:5] == [("wait", 1), ("wait", 2)]


def test_waiting_time_is_reported_apart_from_the_actions_own() -> None:
    action = MoveAction(x=8, y=9, duration_s=0.1, wait_before_s=0.2, wait_after_s=0.3)

    result = perform(action, SleepingMouse())

    assert result.waited_s == pytest.approx(0.5, rel=0.1)
    assert result.duration_s == pytest.approx(0.1, abs=0.05)
    assert ActionResult.model_validate_json(result.model_dump_json()) == result


def test_a_move_starts_from_where_the_pointer_is_after_the_wait() -> None:
    class NudgedMouse(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            self.move_to(Point(500, 500))  # The user moves the mouse meanwhile.

    result = perform(MOVE.model_copy(update={"wait_before_s": 1}), NudgedMouse())

    assert result.start == Point(500, 500)


def test_an_impossible_target_is_refused_without_waiting() -> None:
    mouse = FakeMouseBackend()

    assert not perform(MoveAction(x=99_999, y=0, wait_before_s=60), mouse).ok
    assert mouse.calls == []


def test_a_failed_action_is_not_followed_by_a_wait() -> None:
    class RefusedMouse(FakeMouseBackend):
        def press(self, button: object) -> None:
            raise OSError("input refused")

    mouse = RefusedMouse()

    assert not perform(ClickAction(wait_after_s=60), mouse).ok
    assert ("wait", 60) not in mouse.calls


@pytest.mark.parametrize("field", ["wait_before_s", "wait_after_s"])
@pytest.mark.parametrize("kind", [ClickAction, MouseSettings])
def test_negative_waits_are_refused(field: str, kind: type[ClickAction | MouseSettings]) -> None:
    with pytest.raises(ValidationError, match=field):
        kind.model_validate({field: -1})


def test_nothing_is_pressed_if_the_monitor_disappears_during_the_wait() -> None:
    class UnpluggedMouse(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            super().wait(seconds, check)
            self._monitors = (Area(0, 0, 5, 5),)

    mouse = UnpluggedMouse()
    action = MoveAction(x=8, y=9, hold="left", wait_before_s=1)

    assert "not on any monitor" in (perform(action, mouse).error or "")
    assert mouse.calls == [("wait", 1)]


def test_ctrl_c_during_a_wait_presses_nothing() -> None:
    class InterruptedMouse(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            raise KeyboardInterrupt

    mouse = InterruptedMouse()

    with pytest.raises(KeyboardInterrupt):
        perform(ClickAction(wait_before_s=1), mouse)
    assert mouse.calls == []
