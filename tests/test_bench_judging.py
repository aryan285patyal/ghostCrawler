import pytest

from ghostcrawler import MouseSettings, Point
from ghostcrawler.bench.judging import PageEvent, Seen
from ghostcrawler.path import plan_path

START, TARGET = Point(100, 100), Point(1100, 100)


def seen_move(settings: MouseSettings, asked_s: float = 1, shift: int = 0) -> Seen:
    """What the page sees of a Move, updated 100 times over."""
    path = plan_path(START, TARGET, settings, seed=1)
    events = [
        PageEvent(kind="move", x=path(i / 100).x + shift, y=path(i / 100).y, t=i * 10 * asked_s)
        for i in range(101)
    ]
    return Seen(events, START, TARGET, tolerance=3)


def seen_click(*presses: tuple[str, float], button: str = "left", off: int = 0) -> Seen:
    events = [
        PageEvent.model_validate(
            {"kind": kind, "x": 1100 + off, "y": 100, "t": t, "button": button, "section": "Left"}
        )
        for kind, t in presses
    ]
    return Seen(events, START, TARGET, tolerance=3)


HUMAN = MouseSettings()
ROBOTIC = MouseSettings(curve_std=0, jitter_std_px=0, speed="constant")
NOTHING = Seen([], START, TARGET, tolerance=3)


def test_landing() -> None:
    assert seen_move(HUMAN).landed().ok
    assert seen_move(HUMAN, shift=3).landed().ok
    assert seen_move(HUMAN, shift=12).landed() == (False, "landed 12.0 px from the target")
    assert not NOTHING.landed().ok


@pytest.mark.parametrize(("took_s", "ok"), [(0.7, False), (0.95, True), (1.05, True), (1.2, False)])
def test_time(took_s: float, ok: bool) -> None:
    assert seen_move(HUMAN, asked_s=took_s).took(1).ok == ok
    assert not NOTHING.took(1).ok


def test_route_and_speed_tell_human_from_robotic() -> None:
    human, robotic = seen_move(HUMAN), seen_move(ROBOTIC)

    assert human.wandered().ok and not robotic.wandered().ok
    assert robotic.went_straight().ok and not human.went_straight().ok
    assert human.sped_up_from_rest(1).ok and not robotic.sped_up_from_rest(1).ok
    assert robotic.kept_constant_speed(1).ok and not human.kept_constant_speed(1).ok
    for judged in (NOTHING.wandered(), NOTHING.went_straight(), NOTHING.kept_constant_speed(1)):
        assert not judged.ok


def test_a_good_click_passes_every_finding() -> None:
    findings = seen_click(("down", 0), ("up", 80)).clicked("left", "Left", 0.08)

    assert [finding.detail for finding in findings if not finding.ok] == []
    assert len(findings) == 4


@pytest.mark.parametrize(
    ("seen", "wrong"),
    [
        (NOTHING, "expected one press and release, saw nothing"),
        (seen_click(("down", 0)), "expected one press and release, saw down"),
        (
            seen_click(("down", 0), ("up", 80), ("down", 90), ("up", 170)),
            "expected one press and release, saw down, up, down, up",
        ),
        (seen_click(("down", 0), ("up", 80), button="right"), "right button"),
        (seen_click(("down", 0), ("up", 80), off=12), "pressed 12.0 px from the target"),
        (seen_click(("down", 0), ("up", 1)), "held for 0.00 s of 0.08 s"),
    ],
)
def test_faulty_clicks_are_caught(seen: Seen, wrong: str) -> None:
    findings = seen.clicked("left", "Left", 0.08)

    assert [finding.detail for finding in findings if not finding.ok] == [wrong]


def test_a_click_in_the_wrong_section_is_caught() -> None:
    findings = seen_click(("down", 0), ("up", 80)).clicked("left", "Tiny", 0.08)

    assert [finding.detail for finding in findings if not finding.ok] == ["pressed in section: Left"]


def test_unwanted_input_is_caught() -> None:
    assert NOTHING.pressed_nothing().ok and NOTHING.stayed_still().ok
    assert not seen_click(("down", 0), ("up", 80)).pressed_nothing().ok
    assert not seen_move(HUMAN).stayed_still().ok
