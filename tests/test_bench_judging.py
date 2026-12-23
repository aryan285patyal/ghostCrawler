import pytest

from ghostcrawler import ActionResult, FakeMouseBackend, MouseSettings, MoveAction, Point, perform
from ghostcrawler.bench.checks import CHECKS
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

    assert human.curved().ok and not robotic.curved().ok
    assert not seen_move(MouseSettings(curve_std=0)).curved().ok  # Jitter alone is no Curve.
    assert robotic.went_straight().ok and not human.went_straight().ok
    assert human.sped_up_from_rest(1).ok and not robotic.sped_up_from_rest(1).ok
    assert robotic.kept_constant_speed(1).ok and not human.kept_constant_speed(1).ok
    for judged in (NOTHING.curved(), NOTHING.went_straight(), NOTHING.kept_constant_speed(1)):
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
        (seen_click(("down", 0), ("up", 1)), "pressed for 0.00 s of 0.08 s"),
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
    assert not seen_click(("up", 80)).pressed_nothing().ok
    assert not seen_move(HUMAN).stayed_still().ok


def test_a_move_that_should_take_no_time() -> None:
    at_once = Seen(seen_move(HUMAN).trail[-1:], START, TARGET, tolerance=3)

    assert at_once.moved_at_once().ok
    assert not seen_move(HUMAN, asked_s=0.6).moved_at_once().ok
    assert not NOTHING.moved_at_once().ok


def judge(name: str, result: ActionResult) -> list[str]:
    """What the named check finds wrong when the page saw nothing."""
    check = next(check for check in CHECKS if check.name == name)
    return [finding.detail for finding in check.judge(NOTHING, result) if not finding.ok]


def test_only_a_refusal_for_the_right_reason_counts() -> None:
    impossible = MoveAction(x=999_999, y=0, duration_s=0)
    refusal = perform(impossible, FakeMouseBackend())
    other = refusal.model_copy(update={"error": "Windows did not accept the mouse input"})
    accepted = refusal.model_copy(update={"ok": True, "error": None})

    assert judge("Refuse an impossible click", refusal) == []
    assert judge("Refuse an impossible click", other) == [other.error]
    assert judge("Refuse an impossible click", accepted) == ["was not refused"]
    assert judge("Reach the left edge", other)[0] == other.error


def seen_hold(down_at: int = 0, up_at: int = 101, button: str = "left") -> Seen:
    """What the page sees of a Move with a button pressed and released along the way."""
    events = seen_move(ROBOTIC).trail
    down = events[min(down_at, 100)].model_copy(update={"kind": "down", "button": button})
    up = events[min(up_at, 100)].model_copy(update={"kind": "up", "button": button})
    events.insert(up_at, up)
    events.insert(down_at, down)
    return Seen(events, START, TARGET, tolerance=3)


def test_a_good_hold_passes_every_finding() -> None:
    assert all(finding.ok for finding in seen_hold().held_for_the_move("left"))


@pytest.mark.parametrize(
    ("seen", "wrong"),
    [
        (seen_move(HUMAN), "expected one press and release, saw nothing"),
        (seen_hold(button="right"), "right button"),
        (seen_hold(down_at=50), "pressed 500.0 px from the start"),
        (seen_hold(up_at=50), "released 500.0 px from the target"),
    ],
)
def test_faulty_holds_are_caught(seen: Seen, wrong: str) -> None:
    assert wrong in [finding.detail for finding in seen.held_for_the_move("left") if not finding.ok]


@pytest.mark.parametrize("asked", ["circle", "triangle"])
def test_only_the_figure_asked_for_counts(asked: str) -> None:
    def judged(figure: str, size_px: float = 200, at: float = 0.5, jitter_px: float = 0) -> bool:
        settings = ROBOTIC.model_copy(
            update={"figure": figure, "figure_size_px": size_px, "jitter_std_px": jitter_px}
        )
        path = plan_path(START, TARGET, settings, seed=1, figure_at=at)
        events = [
            PageEvent(kind="move", x=path(i / 100).x, y=path(i / 100).y, t=i * 10)
            for i in range(101)
        ]
        return Seen(events, START, TARGET, tolerance=3).traced(asked, 200).ok

    assert judged(asked)
    assert not judged("none")
    assert not judged({"circle": "triangle", "triangle": "circle"}[asked])
    assert not judged(asked, size_px=150)
    assert not judged(asked, at=0.3)
    assert not judged(asked, jitter_px=8)
    assert not NOTHING.traced(asked, 200).ok


def test_a_figure_on_either_side_counts() -> None:
    settings = ROBOTIC.model_copy(update={"figure": "circle", "figure_size_px": 200})
    path = plan_path(START, TARGET, settings, figure_at=0.5)
    events = [
        PageEvent(kind="move", x=path(i / 100).x, y=2 * START.y - path(i / 100).y, t=i * 10)
        for i in range(101)
    ]

    assert Seen(events, START, TARGET, tolerance=3).traced("circle", 200).ok
