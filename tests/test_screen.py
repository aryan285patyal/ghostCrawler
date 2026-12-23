import sys
from pathlib import Path

import pytest
from PIL import Image

from ghostcrawler import Area, FakeScreen, Point, ScreenError, capture
from ghostcrawler.cli import main

# A second monitor to the left of the primary one and higher up, and a third to its right.
LEFT = Area(-200, -50, 0, 70)
PRIMARY = Area(0, 0, 300, 200)
RIGHT = Area(300, 10, 400, 90)
MONITORS = [RIGHT, LEFT, PRIMARY]


def desktop_with(dots: dict[Point, str]) -> Image.Image:
    """The whole desktop around MONITORS, white apart from single coloured pixels."""
    image = Image.new("RGB", (600, 250), "white")
    for point, colour in dots.items():
        image.paste(colour, (point.x + 200, point.y + 50, point.x + 201, point.y + 51))
    return image


def test_capture_gives_the_image_of_the_monitor_and_the_area_it_covers() -> None:
    desktop = Image.new("RGB", (300, 200), "white")

    screenshot = capture(screen=FakeScreen(desktop))

    assert screenshot.image.size == (300, 200)
    assert screenshot.area == Area(0, 0, 300, 200)


@pytest.mark.parametrize(
    ("number", "area", "seen", "pixel"),
    [
        (1, PRIMARY, Point(0, 0), (0, 0)),
        (1, PRIMARY, Point(299, 199), (299, 199)),
        (2, LEFT, Point(-200, -50), (0, 0)),
        (2, LEFT, Point(-1, 69), (199, 119)),
        (3, RIGHT, Point(310, 30), (10, 20)),
    ],
)
def test_a_position_in_the_image_can_be_traced_to_the_desktop(
    number: int, area: Area, seen: Point, pixel: tuple[int, int]
) -> None:
    screen = FakeScreen(desktop_with({seen: "red"}), MONITORS)

    screenshot = capture(number, screen)

    assert screenshot.area == area
    assert screenshot.image.size == (area.width, area.height)
    assert screenshot.image.getpixel(pixel) == (255, 0, 0)
    assert Point(screenshot.area.left + pixel[0], screenshot.area.top + pixel[1]) == seen


def test_the_primary_monitor_is_the_default() -> None:
    assert capture(screen=FakeScreen(desktop_with({}), MONITORS)).area == PRIMARY


@pytest.mark.parametrize("number", [0, -1, 4])
def test_an_unknown_monitor_is_refused_and_the_valid_ones_are_listed(number: int) -> None:
    with pytest.raises(ScreenError) as refused:
        capture(number, FakeScreen(desktop_with({}), MONITORS))

    assert str(refused.value) == (
        f"There is no monitor {number}. Choose from:\n"
        "1: (0, 0) to (299, 199), primary\n"
        "2: (-200, -50) to (-1, 69)\n"
        "3: (300, 10) to (399, 89)"
    )


def test_a_monitor_that_changes_during_the_capture_is_refused() -> None:
    class Unplugged(FakeScreen):
        def grab(self, area: Area) -> Image.Image:
            image = super().grab(area)
            self._monitors = [PRIMARY]
            return image

    with pytest.raises(ScreenError, match="changed during the screenshot"):
        capture(3, Unplugged(desktop_with({}), MONITORS))


def test_the_command_saves_the_chosen_monitor_as_a_png(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    screen = FakeScreen(desktop_with({Point(-190, -30): "red"}), MONITORS)
    file = tmp_path / "left.png"

    exit_code = main(["screen", "capture", "--monitor", "2", "--output", str(file)], screen=screen)

    assert exit_code == 0
    with Image.open(file) as saved:
        assert saved.format == "PNG"
        assert saved.size == (200, 120)
        assert saved.getpixel((10, 20)) == (255, 0, 0)
    assert capsys.readouterr().out == (
        f"Saved {file}\nIt shows (-200, -50) to (-1, 69) of the desktop\n"
    )


def test_the_command_captures_the_primary_monitor_to_screenshot_png_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    assert main(["screen", "capture"], screen=FakeScreen(desktop_with({}), MONITORS)) == 0

    with Image.open("screenshot.png") as saved:
        assert saved.size == (300, 200)


def test_the_file_is_a_png_whatever_its_name(tmp_path: Path) -> None:
    file = tmp_path / "picture.jpg"
    screen = FakeScreen(desktop_with({}))

    assert main(["screen", "capture", "--output", str(file)], screen=screen) == 0

    with Image.open(file) as saved:
        assert saved.format == "PNG"


def test_the_command_refuses_an_unknown_monitor_and_saves_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "none.png"
    screen = FakeScreen(desktop_with({}), MONITORS)

    assert main(["screen", "capture", "--monitor", "9", "--output", str(file)], screen=screen) == 1

    assert "Error: There is no monitor 9. Choose from:\n1: " in capsys.readouterr().err
    assert not file.exists()


def test_a_file_that_cannot_be_saved_is_explained(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "missing" / "screen.png"
    screen = FakeScreen(desktop_with({}))

    assert main(["screen", "capture", "--output", str(file)], screen=screen) == 1

    assert "Error: " in capsys.readouterr().err


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has a real screen")
def test_other_systems_get_a_clear_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)

    assert main(["screen", "capture"]) == 1

    assert "only works on Windows" in capsys.readouterr().err
