import pytest

from ghostcrawler import FakeMouseBackend, Area, MoveAction, Point, perform


def test_move_puts_the_pointer_on_the_target() -> None:
    mouse = FakeMouseBackend(start=Point(10, 20))

    result = perform(MoveAction(x=800, y=400, duration_s=0), mouse)

    assert result.ok
    assert result.error is None
    assert result.start == Point(10, 20)
    assert result.end == Point(800, 400)
    assert result.duration_s >= 0
    assert mouse.moves == [Point(800, 400)]


# A 1920x1080 primary, a taller monitor on its left and one above. Edges are exclusive.
PRIMARY = Area(left=0, top=0, right=1920, bottom=1080)
LEFT = Area(left=-1440, top=-500, right=0, bottom=2060)
ABOVE = Area(left=0, top=-1200, right=1600, bottom=0)


@pytest.mark.parametrize(
    "target",
    [Point(0, 0), Point(1919, 1079), Point(-1440, -500), Point(-1, 2059), Point(1599, -1)],
)
def test_move_reaches_points_on_every_monitor(target: Point) -> None:
    mouse = FakeMouseBackend(monitors=[PRIMARY, LEFT, ABOVE])

    result = perform(MoveAction(x=target.x, y=target.y, duration_s=0), mouse)

    assert result.ok
    assert result.end == target


@pytest.mark.parametrize(
    "target",
    [Point(1920, 500), Point(500, 1080), Point(-1441, 0), Point(1700, -1), Point(10**12, 0)],
)
def test_move_to_a_point_on_no_monitor_is_refused(target: Point) -> None:
    mouse = FakeMouseBackend(start=Point(5, 5), monitors=[PRIMARY, LEFT, ABOVE])

    result = perform(MoveAction(x=target.x, y=target.y, duration_s=0), mouse)

    assert not result.ok
    assert result.error is not None
    assert f"({target.x}, {target.y}) is not on any monitor" in result.error
    assert result.start == result.end == Point(5, 5)
    assert mouse.moves == []


def test_move_that_lands_on_the_wrong_pixel_is_reported() -> None:
    class OffByOneMouse(FakeMouseBackend):
        def move_to(self, target: Point) -> None:
            super().move_to(Point(target.x - 1, target.y))

    result = perform(MoveAction(x=800, y=400, duration_s=0), OffByOneMouse())

    assert not result.ok
    assert result.end == Point(799, 400)
    assert result.error == "The pointer stopped at (799, 400) instead of (800, 400)"


def test_move_waits_for_a_pointer_that_arrives_late() -> None:
    class LateMouse(FakeMouseBackend):
        stale_reads = 0

        def move_to(self, target: Point) -> None:
            self.before = self.position()
            super().move_to(target)
            self.stale_reads = 3

        def position(self) -> Point:
            if self.stale_reads:
                self.stale_reads -= 1
                return self.before
            return super().position()

    result = perform(MoveAction(x=800, y=400, duration_s=0), LateMouse())

    assert result.ok
    assert result.end == Point(800, 400)


def test_move_the_desktop_refuses_is_reported() -> None:
    class BlockedMouse(FakeMouseBackend):
        def move_to(self, target: Point) -> None:
            raise OSError("Access is denied")

    result = perform(MoveAction(x=800, y=400, duration_s=0), BlockedMouse(start=Point(5, 5)))

    assert not result.ok
    assert result.start == result.end == Point(5, 5)
    assert result.error is not None
    assert "Access is denied" in result.error


def test_pointer_that_cannot_be_read_is_reported_without_moving() -> None:
    class UnreadableMouse(FakeMouseBackend):
        def position(self) -> Point:
            raise OSError("Access is denied")

    mouse = UnreadableMouse()

    result = perform(MoveAction(x=800, y=400, duration_s=0), mouse)

    assert not result.ok
    assert result.start is None
    assert result.end is None
    assert mouse.moves == []


def test_a_nudge_after_arrival_does_not_change_the_result() -> None:
    class NudgedMouse(FakeMouseBackend):
        reads_on_target = 0

        def position(self) -> Point:
            position = super().position()
            if position == Point(800, 400):
                self.reads_on_target += 1
                if self.reads_on_target > 1:
                    return Point(801, 400)
            return position

    result = perform(MoveAction(x=800, y=400, duration_s=0), NudgedMouse())

    assert result.ok
    assert result.end == Point(800, 400)
