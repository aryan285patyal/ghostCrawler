from itertools import pairwise
from pathlib import Path

import pytest
from PIL import Image

from ghostcrawler import FakeMouseBackend, MouseSettings, MoveAction, Point
from ghostcrawler.cli import main
from ghostcrawler.preview import sample_paths, save_preview


class UntouchableMouse(FakeMouseBackend):
    def move_to(self, target: object) -> None:
        raise AssertionError("a preview must not move the pointer")


def preview(output: Path, *args: str) -> int:
    return main(["mouse", "preview", *args, "--output", str(output)], UntouchableMouse())


def test_preview_saves_a_png_and_says_where(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "paths.png"

    assert preview(output, "100", "100", "900", "500", "--jitter", "5") == 0

    with Image.open(output) as image:
        assert image.format == "PNG"
        # Drawn at actual size, so it is at least as big as the Move.
        assert image.width >= 800 and image.height >= 400
    assert str(output) in capsys.readouterr().out


def test_preview_options_do_the_same_as_the_action(tmp_path: Path) -> None:
    options = ["--jitter", "9", "--jitter-spacing", "60", "--seed", "4", "--speed", "constant"]
    options += ["--curve", "0.1"]
    preview(tmp_path / "cli", "0", "0", "500", "90", *options)
    action = MoveAction(
        x=500, y=90, jitter_std_px=9, jitter_spacing_px=60, seed=4, speed="constant", curve_std=0.1
    )
    save_preview(Point(0, 0), action, tmp_path / "python")

    assert (tmp_path / "cli").read_bytes() == (tmp_path / "python").read_bytes()


def test_preview_samples_never_overlap() -> None:
    settings = MouseSettings(curve_std=0.2)
    # An earlier layout made samples overlap at seed 407.
    for seed in range(400, 420):
        # Along a horizontal line, the samples are laid out from top to bottom.
        samples = sample_paths(Point(0, 0), Point(1000, 0), settings, seed)

        for above, below in pairwise(samples):
            assert max(y for _, y in above) < min(y for _, y in below)


def test_preview_with_a_seed_is_repeatable(tmp_path: Path) -> None:
    line = ("0", "0", "600", "0")
    for name, seed in [("a", "1"), ("b", "1"), ("c", "2")]:
        preview(tmp_path / name, *line, "--seed", seed)

    a, b, c = ((tmp_path / name).read_bytes() for name in "abc")
    assert a == b
    assert a != c


def test_preview_shows_the_speed(tmp_path: Path) -> None:
    line = ("0", "0", "600", "0", "--seed", "1", "--jitter", "0", "--curve", "0")
    preview(tmp_path / "natural", *line)
    preview(tmp_path / "constant", *line, "--speed", "constant")

    def marks_near_start(name: str) -> int:
        with Image.open(tmp_path / name) as image:
            # Marks are the only black pixels below the caption.
            strip = image.crop((40, 24, 130, image.height)).convert("L")
            return sum(strip.histogram()[:10])

    assert marks_near_start("natural") > marks_near_start("constant") > 0


@pytest.mark.parametrize(
    "line", [("-500", "-300", "-900", "200"), ("5", "5", "5", "5"), ("5", "5", "6", "5")]
)
def test_preview_works_for_any_direction_and_length(tmp_path: Path, line: tuple[str, ...]) -> None:
    assert preview(tmp_path / "p.png", *line) == 0
    assert (tmp_path / "p.png").exists()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("0", "0", "999999999", "0"), "too far apart"),
        (("0", "0", "9" * 400, "0"), "too far apart"),
        (("0", "0", "9000", "9000", "--jitter", "1000"), "too big to draw"),
        (("0", "0", "500", "0", "--curve", "-1"), "curve_std"),
        (("0", "0", "500", "0", "--jitter", "-1"), "jitter_std_px"),
        (("0", "0", "500", "0", "--jitter-spacing", "0"), "jitter_spacing_px"),
    ],
)
def test_impossible_previews_are_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...], message: str
) -> None:
    assert preview(tmp_path / "p.png", *args) == 1
    assert message in capsys.readouterr().err
    assert not (tmp_path / "p.png").exists()


def test_preview_that_cannot_be_saved_is_explained(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert preview(tmp_path / "missing" / "p.png", "0", "0", "500", "0") == 1
    assert "Error:" in capsys.readouterr().err


def test_figures_are_previewed() -> None:
    settings = MouseSettings(curve_std=0, jitter_std_px=0, figure="circle", figure_size_px=200)

    for line in sample_paths(Point(0, 0), Point(800, 0), settings, seed=1):
        heights = [y for _, y in line]
        assert max(heights) - min(heights) == 200
