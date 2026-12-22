import math
import time

import pytest

from ghostcrawler import FakeMouseBackend, MouseSettings, MoveAction, Point, perform

START, TARGET = Point(100, 900), Point(1500, 200)


def test_timed_move_follows_the_straight_line_without_going_backwards() -> None:
    mouse = FakeMouseBackend(start=START)

    result = perform(MoveAction(x=TARGET.x, y=TARGET.y, duration_s=0.3, jitter_std_px=0, curve_std=0), mouse)

    assert result.ok
    assert result.end == mouse.moves[-1] == TARGET
    assert len(mouse.moves) > 5
    length = math.hypot(1400, -700)
    progress = [0.0]
    for point in mouse.moves:
        x, y = point.x - START.x, point.y - START.y
        assert abs(x * -700 - y * 1400) / length <= 1
        progress.append((x * 1400 + y * -700) / length)
    assert progress == sorted(progress)


def test_constant_speed_is_kept_throughout() -> None:
    class TimedMouse(FakeMouseBackend):
        def __init__(self) -> None:
            super().__init__()
            self.times: list[float] = []

        def move_to(self, target: Point) -> None:
            self.times.append(time.perf_counter())
            super().move_to(target)

    mouse = TimedMouse()
    began = time.perf_counter()
    perform(MoveAction(x=1000, y=0, duration_s=0.4, speed="constant", curve_std=0), mouse)

    assert len(mouse.moves) > 5
    # 1000 px in 0.4 s is 2.5 px per ms. Allow 20 ms for a busy machine.
    for moment, point in zip(mouse.times, mouse.moves, strict=True):
        assert point.x == pytest.approx((moment - began) * 2500, abs=50)


def test_a_late_update_is_caught_up() -> None:
    class StallingMouse(FakeMouseBackend):
        def move_to(self, target: Point) -> None:
            if len(self.moves) == 3:
                time.sleep(0.2)
            super().move_to(target)

    mouse = StallingMouse()

    result = perform(MoveAction(x=1000, y=0, duration_s=0.4), mouse)

    assert result.ok
    assert 0.4 <= result.duration_s < 0.5
    # The update after the stall is at least half way, not one step further on.
    assert mouse.moves[4].x >= 500


def test_sample_rate_sets_how_often_the_pointer_is_updated() -> None:
    mouse = FakeMouseBackend()

    perform(MoveAction(x=1000, y=0), mouse, MouseSettings(duration_s=0.4, sample_rate_hz=10))

    # Updates at 0.1, 0.2 and 0.3 s, then the target.
    # One more is allowed, as a sleep may end a hair early.
    assert len(mouse.moves) in (4, 5)


def test_duration_comes_from_the_settings_unless_the_action_has_one() -> None:
    settings = MouseSettings(duration_s=0.2)

    from_settings = perform(MoveAction(x=800, y=400), FakeMouseBackend(), settings)
    own_duration = perform(MoveAction(x=800, y=400, duration_s=0), FakeMouseBackend(), settings)

    assert from_settings.duration_s >= 0.2
    assert own_duration.duration_s < 0.2


def test_duration_zero_goes_straight_there() -> None:
    mouse = FakeMouseBackend(start=START)

    perform(MoveAction(x=TARGET.x, y=TARGET.y, duration_s=0), mouse)

    assert mouse.moves == [TARGET]


@pytest.mark.parametrize("duration_s", [0, 0.05])
def test_move_to_the_current_position_finishes_cleanly(duration_s: float) -> None:
    mouse = FakeMouseBackend(start=START)

    result = perform(MoveAction(x=START.x, y=START.y, duration_s=duration_s), mouse)

    assert result.ok
    assert set(mouse.moves) == {START}
