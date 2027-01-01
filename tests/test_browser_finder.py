"""Browser coordinates and matching without a browser or desktop."""

import pytest
from PIL import Image

from ghostcrawler import Area, ClickAction, FakeMouseBackend, FakeScreen, Point, perform, perform_all
from ghostcrawler.browser_finder import BrowserPage, BrowserTarget, Viewport, browser_finder


@pytest.mark.parametrize(
    ("ratio", "expected"),
    [
        (1, Point(-1100, -180)), (1.25, Point(-1075, -160)),
        (1.5, Point(-1050, -140)), (1.875, Point(-1013, -110)),
    ],
)
def test_a_named_button_is_clicked_in_physical_pixels(ratio: float, expected: Point) -> None:
    primary = Area(0, 0, 800, 600)
    left = Area(-1280, -300, 0, 600)
    screen = FakeScreen(Image.new("RGB", (2080, 900)), [left, primary])
    mouse = FakeMouseBackend(monitors=[primary, left])
    # The origin is below the toolbar. The frame offset is already in the page coordinates.
    page = BrowserPage(
        Viewport(Point(-1200, -260), 600, 400, ratio),
        (BrowserTarget("button", "Search", (100, 80)), BrowserTarget("link", "Search", (10, 20))),
    )
    finder = browser_finder(lambda: page, screen)
    refused = perform(ClickAction(find="the Search button"), mouse, finder=finder)
    assert not refused.ok and "outside the chosen monitor" in (refused.error or "")
    assert mouse.calls == []
    action = ClickAction(find="the Search button", monitor=2, duration_s=0)
    result = perform(action, mouse, finder=finder)
    assert result.ok and result.end == expected
    assert mouse.position() == expected
    assert ("press", "left") in mouse.calls


@pytest.mark.parametrize(
    ("targets", "reason"),
    [
        ((BrowserTarget("button", "Save", (10, 20)),), "No match"),
        ((BrowserTarget("button", "Search", (10, 20)),
          BrowserTarget("button", "Search", (30, 20))), "Several matches"),
        ((BrowserTarget("button", "The Search", (10, 20)),
          BrowserTarget("button", "Search", (30, 20))), "Several matches"),
        ((BrowserTarget("button", "Search", (0, 0), "hidden"),), "hidden"),
        ((BrowserTarget("button", "Search", (10, 20), "covered"),), "covered"),
        ((BrowserTarget("button", "Search", (10, 400)),), "outside the visible"),
    ],
)
def test_an_unusable_target_never_moves_the_mouse(
    targets: tuple[BrowserTarget, ...], reason: str
) -> None:
    page = BrowserPage(Viewport(Point(20, 100), 600, 400, 1), targets)
    mouse = FakeMouseBackend()
    finder = browser_finder(lambda: page, FakeScreen(Image.new("RGB", (800, 600))))
    result = perform(ClickAction(find="the Search button"), mouse, finder=finder)
    assert not result.ok and reason in (result.error or "")
    if "match" in reason:
        assert all(target.name in (result.error or "") for target in targets)
    assert mouse.calls == []


def test_an_action_looks_up_the_link_again_after_it_moves() -> None:
    viewport = Viewport(Point(20, 100), 600, 400, 1)
    mouse = FakeMouseBackend()

    def read() -> BrowserPage:
        centre = (200, 60) if ("press", "left") in mouse.calls else (100, 40)
        return BrowserPage(viewport, (BrowserTarget("link", "Next page", centre),))

    finder = browser_finder(read, FakeScreen(Image.new("RGB", (800, 600))))
    action = ClickAction(find="the next page link", duration_s=0)
    results = perform_all([action, action], mouse, finder=finder)
    assert [result.end for result in results] == [Point(120, 140), Point(220, 160)]


def test_a_button_that_moves_while_the_pointer_approaches_is_not_clicked() -> None:
    mouse = FakeMouseBackend()

    def read() -> BrowserPage:
        x = 250 if mouse.calls else 100
        return BrowserPage(
            Viewport(Point(20, 100), 600, 400, 1), (BrowserTarget("button", "Go", (x, 40)),)
        )

    finder = browser_finder(read, FakeScreen(Image.new("RGB", (800, 600))))
    result = perform(ClickAction(find="the Go button", duration_s=0), mouse, finder=finder)
    assert not result.ok and "moved" in (result.error or "")
    assert ("press", "left") not in mouse.calls


def test_esc_stops_a_browser_lookup_before_any_input() -> None:
    from threading import Event

    from ghostcrawler import MouseStopped

    looking, release = Event(), Event()

    class StoppedMouse(FakeMouseBackend):
        def escape_pressed(self) -> bool:
            return looking.is_set()

    def read() -> BrowserPage:
        looking.set()
        release.wait(5)
        return BrowserPage(Viewport(Point(0, 0), 800, 600, 1), ())

    mouse = StoppedMouse()
    finder = browser_finder(read, FakeScreen(Image.new("RGB", (800, 600))))
    try:
        with pytest.raises(MouseStopped, match="Esc"):
            perform(ClickAction(find="the Search button"), mouse, finder=finder)
        assert not mouse.calls
    finally:
        release.set()


def test_a_small_pointer_movement_during_the_final_lookup_prevents_the_press() -> None:
    mouse = FakeMouseBackend()

    def read() -> BrowserPage:
        if mouse.calls:
            mouse.move_to(Point(129, 140))
        return BrowserPage(
            Viewport(Point(20, 100), 600, 400, 1), (BrowserTarget("button", "Go", (100, 40)),)
        )

    finder = browser_finder(read, FakeScreen(Image.new("RGB", (800, 600))))
    result = perform(ClickAction(find="the Go button", duration_s=0), mouse, finder=finder)
    assert not result.ok and "pointer moved" in (result.error or "")
    assert ("press", "left") not in mouse.calls
