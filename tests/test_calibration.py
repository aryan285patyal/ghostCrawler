"""Exercise calibration with labelled model replies and known screen pixels."""

from collections.abc import Callable
from random import Random

import pytest
from pydantic import ValidationError

from ghostcrawler.calibration import Calibration, MarkerAnswer, fit_calibration
from ghostcrawler.geometry import Point
from ghostcrawler.reply import Position


def grid(answer: Callable[[Point], Position]) -> list[MarkerAnswer]:
    points = [Point(x, y) for y in (200, 650, 1100) for x in (-1700, -900, -100)]
    return [MarkerAnswer(chr(65 + i), answer(point), point) for i, point in enumerate(points)]


@pytest.mark.parametrize(
    "answer",
    [
        lambda point: ((point.x + 1800) / 1.8, point.y / 1.25),
        lambda point: ((point.x + 1800) / 2, point.y / 3),
        lambda point: (point.x, point.y),
    ],
    ids=["0-1000", "resized-image-pixels", "screen-pixels"],
)
def test_calibration_recovers_physical_pixels(answer: Callable[[Point], Position]) -> None:
    point = Point(-1353, 482)
    check = MarkerAnswer("J", answer(point), point)
    calibration = fit_calibration(grid(answer), [check])

    assert calibration.position(check.answer) == point
    assert calibration.typical_error_px == 0
    assert calibration.largest_error_px == 0


def test_calibration_names_a_wild_answer_even_when_it_would_reverse_a_scale() -> None:
    fit = grid(lambda point: (point.x, point.y))
    fit[0] = MarkerAnswer("A", (30_000, 30_000), fit[0].centre)
    check = MarkerAnswer("J", (-1150, 834), Point(-1150, 834))

    calibration = fit_calibration(fit, [check])

    assert calibration.ignored_marker == "A"
    assert calibration.position(check.answer) == check.centre


def test_calibration_measures_check_error_without_fitting_to_it() -> None:
    checks = [
        MarkerAnswer("J", (-1147, 838), Point(-1150, 834)),
        MarkerAnswer("K", (-1200, 700), Point(-1200, 700)),
        MarkerAnswer("L", (-1350, 690), Point(-1350, 690)),
        MarkerAnswer("M", (-1056, 792), Point(-1050, 800)),
    ]

    calibration = fit_calibration(grid(lambda point: (point.x, point.y)), checks)

    # Known differences of 5, 0, 0 and 10 pixels.
    assert calibration.typical_error_px == pytest.approx(5.59017)
    assert calibration.largest_error_px == 10
    assert calibration.ignored_marker is None


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (lambda point: (point.y, point.x), "swapped axes"),
        (lambda point: (42, 42), "must vary"),
    ],
)
def test_calibration_refuses_unusable_answers(
    answer: Callable[[Point], Position], message: str
) -> None:
    point = Point(-1150, 835)
    with pytest.raises(ValueError, match=message):
        fit_calibration(grid(answer), [MarkerAnswer("J", answer(point), point)])


def test_calibration_requires_enough_grid_markers_to_check_the_line() -> None:
    markers = grid(lambda point: (point.x, point.y))
    with pytest.raises(ValueError, match="At least three fit Markers"):
        fit_calibration([markers[0], markers[4]], [markers[8]])


def test_calibration_requires_separate_check_markers() -> None:
    markers = grid(lambda point: (point.x, point.y))
    with pytest.raises(ValueError, match="separate"):
        fit_calibration(markers, [markers[0]])


def test_diagonal_markers_cannot_distinguish_swapped_axes() -> None:
    diagonal = [
        MarkerAnswer(label, (position, position), Point(position, position))
        for label, position in zip("ABC", (0, 100, 200), strict=True)
    ]
    off_diagonal = MarkerAnswer("D", (50, 100), Point(100, 50))
    with pytest.raises(ValueError, match="off a single line"):
        fit_calibration(diagonal, [off_diagonal])


def test_rms_remains_finite_when_squaring_the_errors_would_overflow() -> None:
    fit = [
        MarkerAnswer(str(i * 3 + j), (i * 1e-148, j * 1e-148), Point(i * 100, j * 100))
        for i in range(3)
        for j in range(3)
    ]
    check = MarkerAnswer("J", (1_000_000, 1_000_000), Point(50, 50))
    calibration = fit_calibration(fit, [check])
    assert calibration.typical_error_px == pytest.approx(1.414213562e156)
    assert calibration.typical_error_px == calibration.largest_error_px


def test_noisy_answers_report_pixel_error_close_to_the_noise_added() -> None:
    rng = Random(19)

    def noisy_answer(point: Point) -> Position:
        # Jitter by a vector with a length of exactly 8 physical pixels.
        dx, dy = rng.choice([(0, 8), (0, -8), (8, 0), (-8, 0)])
        return (point.x + 1800 + dx) / 2, (point.y + dy) / 3

    fit = grid(noisy_answer)
    points = [Point(-1500, 425), Point(-1100, 875), Point(-700, 425), Point(-300, 875)]
    check = [
        MarkerAnswer(chr(74 + index), noisy_answer(point), point)
        for index, point in enumerate(points)
    ]

    calibration = fit_calibration(fit, check)

    assert calibration.typical_error_px == pytest.approx(8, abs=3)
    assert calibration.ignored_marker is None


def test_calibration_can_be_validated_after_saving() -> None:
    check = MarkerAnswer("J", (-1150, 835), Point(-1150, 835))
    calibration = fit_calibration(grid(lambda point: (point.x, point.y)), [check])

    saved = calibration.model_dump_json()
    assert Calibration.model_validate_json(saved).position(check.answer) == check.centre

    invalid = calibration.model_dump()
    invalid["x"]["scale"] = 0
    with pytest.raises(ValidationError):
        Calibration.model_validate(invalid)
