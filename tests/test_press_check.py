"""A button is pressed only on the Working window."""

from collections.abc import Callable

import pytest

from ghostcrawler import (
    Action,
    ActionResult,
    App,
    Area,
    AtPoint,
    ClickAction,
    FakeAppsBackend,
    FakeMouseBackend,
    FakeWindow,
    HoldAction,
    MoveAction,
    Point,
    SwitchAction,
    perform_all,
)

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
BROWSER = App("Browser", id="browser", location=r"C:\Tools\browser.exe")
SWITCH = SwitchAction(app="Notes", title="shopping")

START = Point(150, 150)
"""On the window with notes, and not on what covers a part of it."""
COVERED = Area(200, 100, 300, 300)
CLICK = ClickAction(x=250, y=200, duration_s=0)
DRAG = MoveAction(x=250, y=200, duration_s=0, hold="left")


class Desk:
    """A window with notes in front of one of a browser that fills the screen."""

    def __init__(self) -> None:
        self.mouse = FakeMouseBackend(start=START)
        self.notes = FakeWindow(NOTES, "Shopping list", area=Area(100, 100, 500, 400))
        self.browser = FakeWindow(BROWSER, "Example page")
        self.apps = FakeAppsBackend([NOTES, BROWSER], [self.notes, self.browser])

    def run(self, *actions: Action) -> list[ActionResult]:
        return list(perform_all(actions, self.mouse, apps=self.apps))

    @property
    def pressed(self) -> bool:
        return any(what == "press" for what, _ in self.mouse.calls)


@pytest.fixture
def desk() -> Desk:
    return Desk()


def test_a_click_beside_the_window_presses_nothing_and_says_what_is_there(desk: Desk) -> None:
    _, click = desk.run(SWITCH, ClickAction(x=50, y=50, duration_s=0))

    assert click.error == (
        'At (50, 50) is the window "Example page" and not the Working window "Shopping list", '
        "so nothing was pressed"
    )
    assert not desk.pressed


@pytest.mark.parametrize("action", [CLICK, DRAG])
def test_a_press_on_the_window_works(desk: Desk, action: Action) -> None:
    assert all(result.ok for result in desk.run(SWITCH, action))
    assert desk.pressed


def test_a_drag_out_of_the_window_is_refused_before_the_press(desk: Desk) -> None:
    _, move = desk.run(SWITCH, MoveAction(x=50, y=50, duration_s=0, hold="left"))

    assert "At (50, 50) is the window" in (move.error or "")
    assert not desk.pressed and not desk.mouse.moves


@pytest.mark.parametrize("action", [HoldAction(hold_s=0), DRAG])
def test_a_press_where_the_pointer_is_counts_too(desk: Desk, action: Action) -> None:
    desk.mouse.move_to(Point(50, 50))

    _, result = desk.run(SWITCH, action)

    assert "At (50, 50) is the window" in (result.error or "")
    assert not desk.pressed


@pytest.mark.parametrize("action", [CLICK, DRAG])
def test_what_covers_a_part_of_the_window_is_not_pressed(desk: Desk, action: Action) -> None:
    covering = FakeWindow(BROWSER, "Message", area=COVERED, on_top=True)
    desk.apps.open.append(covering)

    _, result = desk.run(SWITCH, action)

    assert 'is the window "Message"' in (result.error or "")
    assert not desk.pressed


def test_the_desktop_is_not_pressed(desk: Desk) -> None:
    desk.browser.minimised = True

    _, click = desk.run(SWITCH, ClickAction(x=50, y=50, duration_s=0))

    assert "At (50, 50) is the desktop and not" in (click.error or "")
    assert not desk.pressed


@pytest.mark.parametrize("action", [CLICK, DRAG])
def test_a_dialog_or_menu_of_the_window_can_be_pressed(desk: Desk, action: Action) -> None:
    dialog = FakeWindow(NOTES, "Save as", belongs_to=desk.notes, area=COVERED)
    desk.apps.open.append(dialog)
    desk.apps.front = dialog

    assert all(result.ok for result in desk.run(SWITCH, action))
    assert desk.pressed


def test_another_window_of_the_same_app_cannot_be_pressed(desk: Desk) -> None:
    desk.apps.open.append(FakeWindow(NOTES, "Diary", area=COVERED, on_top=True))

    _, click = desk.run(SWITCH, CLICK)

    assert 'is the window "Diary"' in (click.error or "")
    assert not desk.pressed


def test_a_dialog_of_another_window_of_the_same_app_cannot_be_pressed(desk: Desk) -> None:
    other = FakeWindow(NOTES, "Diary")
    find = FakeWindow(NOTES, "Find", belongs_to=other, area=COVERED, on_top=True)
    desk.apps.open += [other, find]

    _, click = desk.run(SWITCH, CLICK)

    assert 'is the window "Find"' in (click.error or "")
    assert not desk.pressed


def when_moved(happen: Callable[[], None]) -> FakeMouseBackend:
    class Watched(FakeMouseBackend):
        def move_to(self, target: Point) -> None:
            super().move_to(target)
            happen()

    return Watched(start=START)


def test_a_window_that_comes_in_the_way_during_the_move_is_noticed(desk: Desk) -> None:
    covering = FakeWindow(BROWSER, "Message", area=COVERED, on_top=True)
    desk.mouse = when_moved(lambda: desk.apps.open.append(covering))

    _, click = desk.run(SWITCH, CLICK)

    assert click.end == Point(250, 200)
    assert 'is the window "Message"' in (click.error or "")
    assert not desk.pressed


def test_a_window_that_is_gone_after_the_move_is_noticed(desk: Desk) -> None:
    desk.mouse = when_moved(lambda: setattr(desk.notes, "showing", False))

    _, click = desk.run(SWITCH, CLICK)

    assert 'is the window "Example page"' in (click.error or "")
    assert not desk.pressed


@pytest.mark.parametrize("action", [CLICK, DRAG, HoldAction(hold_s=0)])
@pytest.mark.parametrize("fails", [False, True])
def test_nothing_is_pressed_if_windows_does_not_say_what_is_there(
    desk: Desk, action: Action, fails: bool
) -> None:
    class Silent(FakeAppsBackend):
        def at_point(self, point: Point) -> AtPoint | None:
            if fails:
                raise OSError("Windows refused")
            return None

    desk.apps = Silent([NOTES, BROWSER], [desk.notes, desk.browser])

    _, result = desk.run(SWITCH, action)

    assert ("Windows refused" if fails else "Windows does not say") in (result.error or "")
    assert not desk.pressed


@pytest.mark.parametrize("action", [CLICK, DRAG])
def test_windows_may_need_a_moment_to_say_what_is_there(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, action: Action
) -> None:
    # As on a real PC, just after a window has come to the front.
    behind = AtPoint('the window "Example page"')
    late: list[AtPoint | None] = [behind, None, behind]
    at_point = desk.apps.at_point
    monkeypatch.setattr(
        desk.apps, "at_point", lambda point: late.pop() if late else at_point(point)
    )

    _, result = desk.run(SWITCH, action)

    assert result.error is None and desk.pressed and not late


def test_a_move_that_presses_nothing_is_not_checked(desk: Desk) -> None:
    assert all(result.ok for result in desk.run(SWITCH, MoveAction(x=50, y=50, duration_s=0)))


def test_nothing_is_checked_without_a_working_window(desk: Desk) -> None:
    class Unasked(FakeAppsBackend):
        def at_point(self, point: Point) -> AtPoint | None:
            raise AssertionError("There is no Working window")

    desk.apps = Unasked([NOTES, BROWSER], [desk.notes, desk.browser])

    results = desk.run(ClickAction(x=50, y=50, duration_s=0), DRAG, HoldAction(hold_s=0))

    assert len(results) == 3 and all(result.ok for result in results)
    assert desk.pressed
