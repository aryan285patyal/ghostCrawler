import time

import pytest

from ghostcrawler import FakeMouseBackend, MouseSettings, MoveAction, Point, perform
from ghostcrawler.path import plan_path

STEPS = [step / 1000 for step in range(1001)]


def travelled(settings: MouseSettings) -> list[int]:
    path = plan_path(Point(0, 0), Point(10_000, 0), settings, seed=1)
    return [path(step).x for step in STEPS]


def test_a_move_speeds_up_then_slows_down_by_default() -> None:
    x = travelled(MouseSettings(curve_std=0))

    # Worked by hand from 10t^3 - 15t^4 + 6t^5 at a quarter, a half and three quarters.
    assert (x[0], x[250], x[500], x[750], x[1000]) == (0, 1035, 5000, 8965, 10_000)
    assert x == sorted(x)


def test_natural_speed_starts_and_ends_at_rest_and_peaks_half_way() -> None:
    # A very long line, so that rounding to whole pixels does not blur the speeds.
    path = plan_path(Point(0, 0), Point(100_000_000, 0), MouseSettings(jitter_std_px=0, curve_std=0))
    x = [path(step).x for step in STEPS]
    speeds = [(b - a) / 100_000 for a, b in zip(x, x[1:], strict=False)]

    assert speeds[0] == pytest.approx(0, abs=0.001)
    assert speeds[-1] == pytest.approx(0, abs=0.001)
    # The published ratio of peak to average speed for the minimum-jerk model.
    assert max(speeds) == pytest.approx(1.87, abs=0.01)
    assert 495 <= speeds.index(max(speeds)) <= 505


def test_constant_speed_covers_equal_distance_in_equal_time() -> None:
    assert travelled(MouseSettings(speed="constant", curve_std=0)) == [10 * step for step in range(1001)]


def test_speed_does_not_change_the_route() -> None:
    def route(settings: MouseSettings) -> set[Point]:
        path = plan_path(Point(0, 0), Point(300, 100), settings, seed=5)
        return {path(step / 20_000) for step in range(20_001)}

    natural = route(MouseSettings(jitter_std_px=10))
    constant = route(MouseSettings(jitter_std_px=10, speed="constant"))

    # Sampling can miss a pixel that the route only just clips, but never strays from it.
    def beside(point: Point, route: set[Point]) -> bool:
        return any(
            Point(point.x + dx, point.y + dy) in route for dx in (-1, 0, 1) for dy in (-1, 0, 1)
        )

    assert all(beside(point, constant) for point in natural)
    assert all(beside(point, natural) for point in constant)


def test_a_natural_move_takes_the_same_time_and_lands_on_target() -> None:
    class TimedMouse(FakeMouseBackend):
        def __init__(self) -> None:
            super().__init__()
            self.seen: list[tuple[float, int]] = []

        def move_to(self, target: Point) -> None:
            self.seen.append((time.perf_counter(), target.x))
            super().move_to(target)

    mouse = TimedMouse()
    began = time.perf_counter()

    result = perform(MoveAction(x=1000, y=0, duration_s=0.4, curve_std=0), mouse)

    assert result.end == Point(1000, 0)
    assert 0.4 <= result.duration_s < 0.5
    early = [x for moment, x in mouse.seen if moment - began <= 0.1]
    late = [x for moment, x in mouse.seen if moment - began >= 0.3]
    assert early and max(early) <= 110
    assert late and min(late) >= 890


def test_an_action_can_choose_its_own_speed() -> None:
    chosen = MoveAction(x=1, y=1, speed="constant").settings_with(MouseSettings())
    left_out = MoveAction(x=1, y=1).settings_with(MouseSettings(speed="constant"))

    assert chosen.speed == left_out.speed == "constant"
