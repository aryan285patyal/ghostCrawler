import random
import statistics

import pytest

from ghostcrawler import Area, FakeMouseBackend, MouseSettings, MoveAction, Point, perform
from ghostcrawler.path import control_offsets, plan_path

START, TARGET = Point(100, 100), Point(1100, 100)
STEPS = [step / 500 for step in range(501)]


def jitter(std_px: float, spacing_px: float = 40) -> MouseSettings:
    return MouseSettings(jitter_std_px=std_px, jitter_spacing_px=spacing_px, speed="constant", curve_std=0)


def test_no_jitter_is_exactly_the_straight_line() -> None:
    path = plan_path(Point(0, 0), Point(300, -150), jitter(0), seed=1)

    assert [path(p) for p in (0, 0.25, 0.5, 1)] == [
        Point(0, 0),
        Point(75, -38),
        Point(150, -75),
        Point(300, -150),
    ]
    assert all(plan_path(START, TARGET, jitter(0), seed=1)(step).y == 100 for step in STEPS)


def test_jitter_leaves_the_line_but_not_the_ends() -> None:
    for seed in range(50):
        path = plan_path(START, TARGET, jitter(10), seed)

        assert path(0) == START
        assert path(1) == TARGET
        assert len({path(step).y for step in STEPS}) > 5


def test_jitter_is_sideways_only() -> None:
    path = plan_path(START, TARGET, jitter(10), seed=3)

    assert [path(step).x for step in STEPS] == [100 + 2 * step for step in range(501)]


def test_jitter_wanders_smoothly_rather_than_vibrating() -> None:
    for seed in range(50):
        path = plan_path(START, TARGET, jitter(5, spacing_px=50), seed)
        sideways = [path(step).y for step in STEPS]

        # 2 px further along the line never jumps sideways by as much as the Jitter itself.
        assert max(abs(b - a) for a, b in zip(sideways, sideways[1:], strict=False)) <= 3


def test_control_offsets_are_normally_distributed() -> None:
    offsets = [
        offset
        for seed in range(400)
        for offset in control_offsets(1000, std_px=5, spacing_px=40, rng=random.Random(seed))
    ]

    assert len(offsets) > 10_000
    assert statistics.mean(offsets) == pytest.approx(0, abs=0.15)
    assert statistics.stdev(offsets) == pytest.approx(5, rel=0.05)
    # About 68% of a normal distribution is within one standard deviation; 58% of a uniform one.
    within = sum(abs(offset) < 5 for offset in offsets) / len(offsets)
    assert within == pytest.approx(0.683, abs=0.02)


def test_larger_spacing_changes_direction_less_often() -> None:
    def turns(spacing_px: float) -> int:
        total = 0
        for seed in range(20):
            path = plan_path(START, TARGET, jitter(20, spacing_px), seed)
            ys = [path(step).y for step in STEPS]
            slopes = [b - a for a, b in zip(ys, ys[1:], strict=False) if a != b]
            total += sum(a * b < 0 for a, b in zip(slopes, slopes[1:], strict=False))
        return total

    assert turns(20) > 2 * turns(100)


def test_a_seed_repeats_the_path_and_no_seed_does_not() -> None:
    def points(seed: int | None) -> list[Point]:
        path = plan_path(START, TARGET, jitter(5), seed)
        return [path(step) for step in STEPS]

    assert points(7) == points(7)
    assert points(7) != points(8)
    assert points(None) != points(None)


def test_jitter_is_clamped_to_the_edge_of_the_desktop() -> None:
    # Two monitors, so the desktop runs from x = -800. The Move runs along its top edge.
    desktop = [Area(-800, 0, 0, 600), Area(0, 0, 1920, 1080)]
    mouse = FakeMouseBackend(start=Point(-700, 0), monitors=desktop)

    result = perform(
        MoveAction(x=1900, y=0, duration_s=0.2, jitter_std_px=30, seed=1),
        mouse,
        MouseSettings(sample_rate_hz=1000, curve_std=0),
    )

    assert result.ok
    ys = [point.y for point in mouse.moves]
    assert min(ys) == 0
    assert ys.count(0) > 10
    assert max(ys) > 5


@pytest.mark.parametrize("target", [Point(101, 100), Point(105, 103), Point(100, 139), START])
def test_moves_shorter_than_one_spacing_work(target: Point) -> None:
    for seed in range(20):
        path = plan_path(START, target, jitter(5, spacing_px=40), seed)

        assert path(0) == START
        assert path(1) == target
        assert all(abs(path(step).x - 100) < 60 for step in STEPS)


def test_move_with_jitter_lands_on_target_in_the_same_time() -> None:
    mouse = FakeMouseBackend(start=START)

    result = perform(
        MoveAction(x=1100, y=100, duration_s=0.3, jitter_std_px=15, jitter_spacing_px=20, curve_std=0),
        mouse,
    )

    assert result.end == mouse.moves[-1] == TARGET
    assert 0.3 <= result.duration_s < 0.4
    assert len({point.y for point in mouse.moves}) > 5


def test_jitter_comes_from_the_settings_unless_the_action_has_its_own() -> None:
    settings = MouseSettings(duration_s=0.1, jitter_std_px=20, curve_std=0)
    from_settings, own = FakeMouseBackend(start=START), FakeMouseBackend(start=START)

    perform(MoveAction(x=1100, y=100), from_settings, settings)
    perform(MoveAction(x=1100, y=100, jitter_std_px=0), own, settings)

    assert len({point.y for point in from_settings.moves}) > 1
    assert {point.y for point in own.moves} == {100}
