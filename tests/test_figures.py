import math

import pytest
from pydantic import ValidationError

from ghostcrawler import (
    Area,
    FakeMouseBackend,
    MouseSettings,
    MoveAction,
    Point,
    perform,
)
from ghostcrawler.action_file import read_actions
from ghostcrawler.figures import FIGURES
from ghostcrawler.path import PathError, plan_path

START, TARGET = Point(100, 500), Point(1100, 500)
SCREEN = (Area(0, 0, 1920, 1080),)
PLAIN = MouseSettings(curve_std=0, jitter_std_px=0, speed="constant", figure_size_px=200)
HUMAN = MouseSettings(figure_size_px=200)


def points(
    settings: MouseSettings,
    figure: str,
    seed: int | None = 1,
    at: float | None = 0.5,
    steps: int = 4000,
    **options: object,
) -> list[Point]:
    settings = settings.model_copy(update={"figure": figure})
    start, target = options.get("start", START), options.get("target", TARGET)
    monitors = options.get("monitors", SCREEN)
    path = plan_path(start, target, settings, seed, monitors, figure_at=at)  # type: ignore[arg-type]
    return [path(i / steps) for i in range(steps + 1)]


def corners(path: list[Point]) -> list[Point]:
    """Where the direction changes by more than 60 degrees within about 10 pixels."""
    distinct = [p for p, q in zip(path, path[1:], strict=False) if p != q]
    sharp: list[Point] = []
    for a, b, c in zip(distinct, distinct[10:], distinct[20:], strict=False):
        turn = math.atan2(c.y - b.y, c.x - b.x) - math.atan2(b.y - a.y, b.x - a.x)
        if abs(math.remainder(turn, math.tau)) > math.radians(60):
            if not sharp or math.dist((b.x, b.y), (sharp[-1].x, sharp[-1].y)) > 20:
                sharp.append(b)
    return sharp


def test_a_circle_is_traced_half_way_and_the_move_carries_on() -> None:
    path = points(PLAIN, "circle")
    off_line = [p for p in path if abs(p.y - 500) > 1]

    assert path[0] == START and path[-1] == TARGET
    assert all(math.dist((p.x, p.y), (600, 600)) == pytest.approx(100, abs=1) for p in off_line)
    assert min(p.x for p in off_line) == 500 and max(p.x for p in off_line) == 700
    assert max(p.y for p in off_line) == 700


def test_a_triangle_has_three_corners_and_straight_sides() -> None:
    path = points(PLAIN, "triangle")
    height = round(200 * math.sqrt(3) / 2)
    ends = [(600, 500), (500, 500 + height), (700, 500 + height)]

    assert {min(ends, key=lambda e: math.dist(e, (c.x, c.y))) for c in corners(path)} == set(ends)
    assert all(min(math.dist(e, (c.x, c.y)) for e in ends) < 12 for c in corners(path))
    for p in path:
        sides = [(START.x, START.y, TARGET.x, TARGET.y)]
        sides += [(*a, *b) for a in ends for b in ends if a < b]
        gaps = [
            abs((bx - ax) * (p.y - ay) - (by - ay) * (p.x - ax)) / math.dist((ax, ay), (bx, by))
            for ax, ay, bx, by in sides
        ]
        assert min(gaps) < 1


@pytest.mark.parametrize("figure", sorted(FIGURES))
@pytest.mark.parametrize("settings", [PLAIN, HUMAN])
def test_the_line_is_rejoined_where_it_was_left(figure: str, settings: MouseSettings) -> None:
    for seed in range(20):
        path = points(settings, figure, seed)
        without = points(settings.model_copy(update={"jitter_std_px": 0}), "none", seed)
        # The Figure adds its own length, during which the line is not followed.
        visits = [
            i
            for i, p in enumerate(path)
            if math.dist((p.x, p.y), (without[2000].x, without[2000].y)) < 25
        ]
        gaps = [b - a for a, b in zip(visits, visits[1:], strict=False) if b - a > 100]
        assert len(gaps) == 1
        steps = [math.dist((a.x, a.y), (b.x, b.y)) for a, b in zip(path, path[1:], strict=False)]
        assert max(steps) < 3  # Nothing jumps where the line meets the Figure.


@pytest.mark.parametrize("figure", sorted(FIGURES))
def test_the_figure_is_traced_without_jitter(figure: str) -> None:
    shaky = PLAIN.model_copy(update={"jitter_std_px": 8.0})

    for seed in range(10):
        clean, shaken = points(PLAIN, figure, seed), points(shaky, figure, seed)
        length = 1000 + 200 * (math.pi if figure == "circle" else 3)
        first, last = (math.ceil(4000 * d / length) for d in (500, length - 500))
        assert shaken[first : last - 1] == clean[first : last - 1]
        assert shaken != clean
        steps = [math.dist((a.x, a.y), (b.x, b.y)) for a, b in zip(shaken, shaken[1:], strict=False)]
        assert max(steps) < 4  # Nothing jumps where the line meets the Figure.


def test_the_speed_applies_along_the_whole_path() -> None:
    path = points(PLAIN, "circle")
    strides = [
        math.dist((a.x, a.y), (b.x, b.y)) for a, b in zip(path[::100], path[100::100], strict=False)
    ]

    assert strides == pytest.approx([(1000 + 200 * math.pi) / 40] * 40, rel=0.06)


def test_the_place_is_random_but_not_near_the_ends() -> None:
    joins = []
    for seed in range(300):
        path = points(PLAIN, "triangle", seed, at=None, steps=1000)
        joins.append(next(p.x for p in path if p.y > 501) - 100)

    assert 195 < min(joins) < 230
    assert 770 < max(joins) < 810


def test_random_picks_every_figure_and_a_seed_repeats_it() -> None:
    chosen = set()
    for seed in range(40):
        path = points(PLAIN, "random", seed, at=None, steps=400)
        assert path == points(PLAIN, "random", seed, at=None, steps=400)
        matches = [
            name for name in FIGURES if path == points(PLAIN, name, seed, at=None, steps=400)
        ]
        assert len(matches) == 1
        chosen |= set(matches)

    assert chosen == set(FIGURES)


@pytest.mark.parametrize("figure", sorted(FIGURES))
def test_a_figure_that_does_not_fit_goes_on_the_other_side(figure: str) -> None:
    def heights(y: int) -> tuple[int, int]:
        path = points(PLAIN, figure, start=Point(100, y), target=Point(1100, y))
        assert all(p in SCREEN[0] for p in path)
        return min(p.y for p in path), max(p.y for p in path)

    assert heights(0)[0] == 0 and heights(0)[1] > 170
    assert heights(1079)[1] == 1079 and heights(1079)[0] < 1079 - 170


def test_a_figure_does_not_cross_a_gap_between_monitors() -> None:
    # The second monitor is shorter, so there is nothing below it.
    monitors = (Area(0, 0, 700, 1080), Area(700, 0, 1920, 520))

    path = points(PLAIN, "circle", at=0.8, monitors=monitors)

    assert max(p.y for p in path) == 500
    assert all(any(p in monitor for monitor in monitors) for p in path)


def test_a_random_place_is_one_with_room() -> None:
    # A Figure only fits where the line is near its end.
    monitors = (Area(0, 480, 700, 520), Area(700, 0, 1920, 1080))

    for seed in range(40):
        path = points(PLAIN, "circle", seed, at=None, steps=1000, monitors=monitors)
        assert all(any(p in monitor for monitor in monitors) for p in path)
        assert max(abs(p.y - 500) for p in path) >= 199


def test_a_curve_that_runs_off_the_screen_can_still_have_a_figure() -> None:
    for seed in range(20):
        path = points(HUMAN, "circle", seed, start=Point(100, 0), target=Point(1100, 0))
        assert all(p in SCREEN[0] for p in path)
        assert max(p.y for p in path) > 190


def test_a_figure_that_fits_nowhere_is_refused_before_anything_moves() -> None:
    mouse = FakeMouseBackend(monitors=[Area(0, 0, 800, 150)])
    action = MoveAction(x=700, y=70, figure="circle", figure_size_px=200, hold="left")

    result = perform(action, mouse)

    assert result.error == "A circle 200 px wide does not fit on either side of the Move here"
    assert mouse.calls == []
    with pytest.raises(PathError):
        points(PLAIN, "circle", monitors=(Area(0, 400, 1920, 600),))


def test_a_move_to_where_the_pointer_is_can_still_trace_a_figure() -> None:
    path = points(HUMAN, "circle", start=START, target=START)

    assert path[0] == path[-1] == START
    assert max(p.y for p in path) - min(p.y for p in path) == pytest.approx(200, abs=2)


def test_no_figure_gives_the_same_path_as_ever() -> None:
    # Recorded before there were Figures.
    before = [
        Point(100, 500),
        Point(108, 498),
        Point(157, 486),
        Point(261, 462),
        Point(415, 447),
        Point(600, 437),
        Point(784, 444),
        Point(938, 468),
        Point(1043, 487),
        Point(1092, 498),
        Point(1100, 500),
    ]

    assert points(MouseSettings(), "none", 7, steps=10) == before


def test_a_figure_does_not_change_the_time_or_the_landing() -> None:
    mouse = FakeMouseBackend()

    result = perform(MoveAction(x=900, y=500, duration_s=0.3, figure="triangle"), mouse)

    assert result.ok
    assert result.end == mouse.moves[-1] == Point(900, 500)
    assert 0.3 <= result.duration_s < 0.4


def test_figures_work_in_action_files() -> None:
    text = "actions: [{type: move, x: 1, y: 2, figure: circle, figure_size_px: 80, figure_at: 0.5}]"

    assert read_actions(text) == [
        MoveAction(x=1, y=2, figure="circle", figure_size_px=80, figure_at=0.5)
    ]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"figure": "square"}, "must be none, circle, triangle or random"),
        ({"figure_size_px": 0}, "greater than or equal to 1"),
        ({"figure_at": 1.5}, "less than or equal to 1"),
    ],
)
def test_impossible_figures_are_refused(fields: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        MoveAction.model_validate({"x": 1, "y": 2, **fields})
