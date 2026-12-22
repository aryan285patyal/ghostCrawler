import math
import statistics
from itertools import pairwise

import pytest

from ghostcrawler import Area, FakeMouseBackend, MouseSettings, MoveAction, Point, perform
from ghostcrawler.path import PointerPath, plan_path

# A long line, so that rounding to whole pixels does not blur the shape.
LONG = 1_000_000
GOLDEN = [(100, 900), (109, 894), (172, 877), (290, 804), (482, 744), (703, 656), (919, 560), (1104, 481), (1233, 435), (1290, 404), (1300, 400)]
STEPS = [step / 200 for step in range(201)]


def curved(curve_std: float = 0.03, seed: int | None = None, length: int = LONG) -> PointerPath:
    settings = MouseSettings(curve_std=curve_std, jitter_std_px=0, speed="constant")
    return plan_path(Point(0, 0), Point(length, 0), settings, seed)


def widest(path: PointerPath) -> Point:
    return max((path(step) for step in STEPS), key=lambda point: abs(point.y))


def test_no_curve_gives_the_path_from_before_curves_existed() -> None:
    settings = MouseSettings(curve_std=0, jitter_std_px=10)
    path = plan_path(Point(100, 900), Point(1300, 400), settings, seed=5)

    # Recorded from the version before this feature.
    assert [(path(i / 10).x, path(i / 10).y) for i in range(11)] == GOLDEN


def test_a_move_bows_to_one_side_by_default() -> None:
    path = plan_path(Point(0, 0), Point(LONG, 0), MouseSettings(jitter_std_px=0), seed=1)

    assert abs(widest(path).y) > LONG / 1000
    assert (path(0), path(1)) == (Point(0, 0), Point(LONG, 0))


def test_bows_are_normally_distributed_to_either_side() -> None:
    bows = [widest(curved(0.05, seed)).y / LONG for seed in range(3000)]

    assert statistics.mean(bows) == pytest.approx(0, abs=0.003)
    assert statistics.stdev(bows) == pytest.approx(0.05, rel=0.05)
    within = sum(abs(bow) < 0.05 for bow in bows) / len(bows)
    assert within == pytest.approx(0.683, abs=0.03)


def test_the_widest_point_is_between_30_and_70_percent_of_the_way() -> None:
    places = [widest(curved(seed=seed)).x / LONG for seed in range(500)]

    assert 0.29 <= min(places) < 0.35
    assert 0.65 < max(places) <= 0.71


def test_a_curve_turns_only_one_way_without_corners_or_s_shapes() -> None:
    for seed in range(100):
        path = curved(seed=seed)
        points = [path(step) for step in STEPS]
        headings = [
            math.atan2(b.y - a.y, b.x - a.x) for a, b in pairwise(points)
        ]
        turns = [b - a for a, b in pairwise(headings)]

        # Always turning the same way, give or take rounding, and never sharply.
        side = 1 if sum(turns) > 0 else -1
        assert min(turn * side for turn in turns) > -0.0005
        assert max(abs(turn) for turn in turns) < 0.1


def test_constant_speed_stays_constant_around_a_curve() -> None:
    for seed in range(20):
        path = curved(0.2, seed)
        points = [path(step) for step in STEPS]
        strides = [math.hypot(b.x - a.x, b.y - a.y) for a, b in pairwise(points)]

        assert max(strides) / min(strides) < 1.05


def test_a_seed_repeats_the_curve_and_no_seed_does_not() -> None:
    assert widest(curved(seed=7)) == widest(curved(seed=7))
    assert widest(curved(seed=7)) != widest(curved(seed=8))
    assert widest(curved()) != widest(curved())


def test_changing_the_jitter_does_not_change_the_curve() -> None:
    def bow(jitter_spacing_px: float) -> int:
        settings = MouseSettings(curve_std=0.1, jitter_spacing_px=jitter_spacing_px)
        return widest(plan_path(Point(0, 0), Point(10_000, 0), settings, seed=3)).y

    assert bow(40) == pytest.approx(bow(200), abs=20)


@pytest.mark.parametrize("target", [Point(100, 100), Point(101, 100), Point(97, 104)])
def test_very_short_curved_moves_work(target: Point) -> None:
    for seed in range(50):
        path = plan_path(Point(100, 100), target, MouseSettings(curve_std=0.5), seed)

        assert (path(0), path(1)) == (Point(100, 100), target)
        assert all(abs(path(step).x - 100) < 30 for step in STEPS)


def test_a_curved_move_lands_on_target_in_the_same_time() -> None:
    mouse = FakeMouseBackend(start=Point(100, 500))

    result = perform(MoveAction(x=1500, y=500, duration_s=0.3, curve_std=0.1, seed=1), mouse)

    assert result.end == mouse.moves[-1] == Point(1500, 500)
    assert 0.3 <= result.duration_s < 0.4
    assert max(abs(point.y - 500) for point in mouse.moves) > 10


def test_a_curve_is_clamped_to_the_edge_of_the_desktop() -> None:
    highest, lowest = [], []
    for seed in range(4):
        mouse = FakeMouseBackend(start=Point(0, 0), monitors=[Area(0, 0, 1920, 1080)])
        perform(MoveAction(x=1900, y=0, duration_s=0.1, curve_std=0.2, seed=seed), mouse)
        highest.append(min(point.y for point in mouse.moves))
        lowest.append(max(point.y for point in mouse.moves))

    assert min(highest) == 0
    # Some of these bow down into the screen and some would have bowed off it.
    assert max(lowest) > 50 and min(lowest) < 20
