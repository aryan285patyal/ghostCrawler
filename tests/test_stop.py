import json
import time
from pathlib import Path

import pytest

from ghostcrawler import (
    Action,
    Area,
    ClickAction,
    FakeMouseBackend,
    HoldAction,
    MouseSettings,
    MouseStopped,
    MoveAction,
    Point,
    perform,
    perform_all,
)
from ghostcrawler.backend import StopCheck
from ghostcrawler.cli import main
from ghostcrawler.settings import Button


class Desk(FakeMouseBackend):
    """A mouse whose user does something just after a number of its own inputs."""

    def __init__(
        self, after: int, escape: bool = False, nudge: tuple[int, int] = (0, 0), times: int = 1
    ) -> None:
        super().__init__(start=Point(500, 500))
        self.after = range(after, after + times)
        self.presses_escape = escape
        self.nudge = nudge
        self.escaped = False
        self.pending = (0, 0)

    def _user_acts(self) -> None:
        if len(self.calls) in self.after:
            self.escaped = self.escaped or self.presses_escape
            self.pending = self.nudge

    def escape_pressed(self) -> bool:
        # The hand moves between the program's own inputs, not during one.
        (x, y), self.pending = self.pending, (0, 0)
        self._position = Point(self._position.x + x, self._position.y + y)
        pressed, self.escaped = self.escaped, False
        return pressed

    def move_to(self, target: Point) -> None:
        super().move_to(target)
        self._user_acts()

    def press(self, button: Button) -> None:
        super().press(button)
        self._user_acts()

    def release(self, button: Button) -> None:
        super().release(button)
        self._user_acts()

    def wait(self, seconds: float, check: StopCheck) -> None:
        self.calls.append(("wait", seconds))
        self._user_acts()
        check()


MOVE = MoveAction(x=900, y=600, duration_s=0.3)
BY_HAND = "the mouse was moved by hand"
STOPS = pytest.mark.parametrize(
    ("stop", "reason"),
    [({"escape": True}, "Esc was pressed"), ({"nudge": (60, 0)}, BY_HAND)],
)


@STOPS
def test_a_move_stops_at_once(stop: dict[str, object], reason: str) -> None:
    mouse = Desk(5, **stop)  # type: ignore[arg-type]

    with pytest.raises(MouseStopped, match=reason):
        perform(MOVE, mouse)
    assert len(mouse.moves) == 5


@STOPS
def test_a_figure_stops_at_once(stop: dict[str, object], reason: str) -> None:
    mouse = Desk(15, **stop)  # type: ignore[arg-type]

    with pytest.raises(MouseStopped, match=reason):
        perform(MOVE.model_copy(update={"figure": "circle"}), mouse)
    assert len(mouse.moves) == 15


@STOPS
@pytest.mark.parametrize(
    "action",
    [
        HoldAction(button="right", hold_s=5),
        ClickAction(button="right"),
        MOVE.model_copy(update={"hold": "right"}),
    ],
)
def test_a_stop_releases_the_button(
    stop: dict[str, object], reason: str, action: Action
) -> None:
    mouse = Desk(2, **stop)  # type: ignore[arg-type]

    with pytest.raises(MouseStopped, match=reason):
        perform(action, mouse)
    assert mouse.calls[0] == ("press", "right")
    assert mouse.calls[-1] == ("release", "right")
    assert len(mouse.calls) == 3


@STOPS
def test_the_wait_after_a_move_can_be_stopped(stop: dict[str, object], reason: str) -> None:
    mouse = Desk(2, **stop)  # type: ignore[arg-type]

    with pytest.raises(MouseStopped, match=reason):
        perform(MoveAction(x=9, y=9, duration_s=0, wait_after_s=5), mouse)


@STOPS
def test_a_stop_ends_the_whole_list(stop: dict[str, object], reason: str) -> None:
    move = MoveAction(x=9, y=9, duration_s=0)
    actions: list[Action] = [move, move.model_copy(update={"wait_before_s": 5}), move]
    mouse = Desk(2, **stop)  # type: ignore[arg-type]
    results = []

    with pytest.raises(MouseStopped, match=reason):
        for result in perform_all(actions, mouse):
            results.append(result)
    assert len(results) == 1
    assert mouse.calls == [("move", Point(9, 9)), ("wait", 5)]


@STOPS
def test_a_stop_between_actions_is_noticed(stop: dict[str, object], reason: str) -> None:
    mouse = Desk(3, **stop)  # type: ignore[arg-type]
    actions = [ClickAction(), ClickAction()]

    with pytest.raises(MouseStopped, match=reason):
        list(perform_all(actions, mouse))
    assert len(mouse.calls) == 3


def test_the_mouse_is_free_until_it_is_first_used() -> None:
    mouse = Desk(1, nudge=(300, 0))

    result = perform(MOVE.model_copy(update={"wait_before_s": 5}), mouse)

    assert result.ok and result.start == Point(800, 500)


def test_esc_stops_the_first_wait() -> None:
    mouse = Desk(1, escape=True)

    with pytest.raises(MouseStopped):
        perform(MOVE.model_copy(update={"wait_before_s": 5}), mouse)
    assert mouse.moves == []


def test_esc_pressed_before_the_command_is_ignored() -> None:
    mouse = Desk(99)
    mouse.escaped = True

    assert perform(ClickAction(), mouse).ok


def test_a_slow_steady_push_adds_up() -> None:
    mouse = Desk(5, nudge=(6, 0), times=30)

    with pytest.raises(MouseStopped, match=BY_HAND):
        perform(MOVE, mouse)
    assert len(mouse.moves) < 20


@pytest.mark.parametrize("target", [Point(520, 500), Point(600, 500), Point(500, 501)])
@pytest.mark.parametrize("px_per_s", [-600, -150, -60, 60, 150, 600])
def test_a_push_during_a_slow_move_is_never_missed(target: Point, px_per_s: int) -> None:
    class PushedMouse(FakeMouseBackend):
        """The hand keeps moving, and only the program's own Moves undo it."""

        began = time.perf_counter()
        pushed = 0

        def escape_pressed(self) -> bool:
            total = round((time.perf_counter() - self.began) * px_per_s)
            self._position = Point(self._position.x + total - self.pushed, self._position.y)
            self.pushed = total
            return False

    mouse = PushedMouse(start=Point(500, 500))

    with pytest.raises(MouseStopped, match=BY_HAND):
        perform(MoveAction(x=target.x, y=target.y, duration_s=2), mouse)
    assert 38 <= abs(mouse.pushed) <= 60


@STOPS
def test_a_stop_on_arrival_is_not_lost(stop: dict[str, object], reason: str) -> None:
    mouse = Desk(1, **stop)  # type: ignore[arg-type]

    with pytest.raises(MouseStopped, match=reason):
        perform(MoveAction(x=9, y=9, duration_s=0), mouse)


def test_small_knocks_do_not_add_up_over_a_long_list() -> None:
    mouse = Desk(1, nudge=(5, 0), times=999)

    assert all(result.ok for result in perform_all([ClickAction()] * 20, mouse))


@pytest.mark.parametrize("nudge", [(3, 0), (0, -20)])
def test_a_small_knock_does_not_stop_it(nudge: tuple[int, int]) -> None:
    assert perform(MOVE, Desk(5, nudge=nudge)).ok


def test_its_own_movement_never_stops_it() -> None:
    mouse = FakeMouseBackend(start=Point(100, 100))
    settings = MouseSettings(duration_s=0.05, jitter_std_px=60, jitter_spacing_px=5)
    actions = [MoveAction(x=100 + i % 2 * 1500, y=100 + i * 9, seed=i) for i in range(100)]

    assert [result.ok for result in perform_all(actions, mouse, settings)] == [True] * 100


def test_a_pointer_that_arrives_late_does_not_stop_it() -> None:
    class LateMouse(FakeMouseBackend):
        """Reports the old place the first time it is asked after each Move."""

        late = False

        def move_to(self, target: Point) -> None:
            self.old = self._position
            super().move_to(target)
            self.late = True

        def position(self) -> Point:
            late, self.late = self.late, False
            return self.old if late else self._position

    assert perform(MoveAction(x=1500, y=900, duration_s=0.3), LateMouse()).ok


def test_a_pointer_kept_on_the_monitors_by_windows_does_not_stop_it() -> None:
    monitors = (Area(0, 0, 1000, 400), Area(1000, 300, 2000, 1000))

    class KeptMouse(FakeMouseBackend):
        def move_to(self, target: Point) -> None:
            super().move_to(target)
            near = [monitor.nearest(target) for monitor in monitors]
            self._position = min(near, key=lambda p: abs(p.x - target.x) + abs(p.y - target.y))

    mouse = KeptMouse(start=Point(100, 0), monitors=monitors)

    assert perform(MoveAction(x=1900, y=900, duration_s=0.4), mouse).ok


def test_a_stop_is_reported_even_if_the_release_fails() -> None:
    class StuckMouse(Desk):
        def release(self, button: Button) -> None:
            raise OSError("no")

    with pytest.raises(MouseStopped, match="Esc was pressed.*left button may still be pressed: no"):
        perform(HoldAction(hold_s=5), StuckMouse(2, escape=True))


def test_a_stopped_command_has_its_own_exit_code(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["mouse", "hold", "--for", "5"], Desk(2, escape=True)) == 3
    assert capsys.readouterr().err == "Stopped: Esc was pressed\n"


def test_a_stopped_file_says_which_action(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "actions.json"
    file.write_text(json.dumps({"actions": [{"type": "click"}] * 3}), encoding="utf-8")

    assert main(["run", str(file)], Desk(5, nudge=(0, 60))) == 3
    output = capsys.readouterr()
    assert output.err == "Stopped during Action 2: the mouse was moved by hand\n"
    assert output.out.count("Clicked") == 1
