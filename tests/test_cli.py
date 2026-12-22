import sys
import time

import pytest

from ghostcrawler import FakeMouseBackend, Area, MoveAction, Point, perform
from ghostcrawler.cli import main


def test_position_prints_the_pointer_coordinates(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["mouse", "position"], FakeMouseBackend(start=Point(-12, 345)))

    assert exit_code == 0
    assert capsys.readouterr().out == "-12 345\n"


def test_move_does_the_same_as_performing_the_action() -> None:
    from_cli, from_python = FakeMouseBackend(), FakeMouseBackend()

    exit_code = main(["mouse", "move", "800", "400", "--duration", "0"], from_cli)
    perform(MoveAction(x=800, y=400, duration_s=0), from_python)

    assert exit_code == 0
    assert from_cli.moves == from_python.moves == [Point(800, 400)]


def test_move_accepts_negative_coordinates() -> None:
    mouse = FakeMouseBackend(monitors=[Area(-1920, -200, 0, 880)])

    assert main(["mouse", "move", "-100", "-50", "--duration", "0"], mouse) == 0
    assert mouse.position() == Point(-100, -50)


def test_refused_move_explains_itself_and_fails(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["mouse", "move", "5000", "400", "--duration", "0"], FakeMouseBackend())

    output = capsys.readouterr()
    assert exit_code == 1
    assert output.out == ""
    assert "(5000, 400) is not on any monitor" in output.err


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has a real mouse")
@pytest.mark.parametrize("command", [["position"], ["move", "800", "400", "--duration", "0"]])
def test_other_systems_get_a_clear_error(
    command: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["mouse", *command]) == 1
    assert "only works on Windows" in capsys.readouterr().err


def test_duration_option_sets_how_long_the_move_takes() -> None:
    mouse = FakeMouseBackend()
    began = time.perf_counter()

    assert main(["mouse", "move", "800", "400", "--duration", "0.2"], mouse) == 0

    assert 0.2 <= time.perf_counter() - began < 0.4
    assert len(mouse.moves) > 1


def test_negative_duration_is_refused_readably(capsys: pytest.CaptureFixture[str]) -> None:
    mouse = FakeMouseBackend()

    assert main(["mouse", "move", "800", "400", "--duration", "-1"], mouse) == 1

    error = capsys.readouterr().err
    assert error == "Error: duration_s: Input should be greater than or equal to 0\n"
    assert mouse.moves == []


def test_jitter_options_do_the_same_as_the_action() -> None:
    from_cli, from_python = PathMouse(), PathMouse()

    options = ["--jitter", "30", "--jitter-spacing", "60", "--seed", "4", "--duration", "0.2"]
    main(["mouse", "move", "1000", "500", *options], from_cli)
    action = MoveAction(
        x=1000, y=500, duration_s=0.2, jitter_std_px=30, jitter_spacing_px=60, seed=4
    )
    perform(action, from_python)

    # Updates fall at slightly different moments, so compare how far each strays from the line.
    assert from_cli.widest() == pytest.approx(from_python.widest(), abs=3)
    assert from_cli.widest() > 10


class PathMouse(FakeMouseBackend):
    def __init__(self) -> None:
        super().__init__(start=Point(0, 0))

    def widest(self) -> float:
        return max(abs(point.y * 2 - point.x) / 5**0.5 for point in self.moves)


def test_speed_option_reaches_the_move() -> None:
    def early_share(speed: str) -> float:
        mouse = FakeMouseBackend()
        options = ["--speed", speed, "--duration", "0.4"]
        assert main(["mouse", "move", "1000", "0", *options], mouse) == 0
        # The share of updates spent in the first tenth of the way.
        return sum(point.x < 100 for point in mouse.moves) / len(mouse.moves)

    assert early_share("constant") < 0.15
    assert early_share("natural") > 0.18


def test_unknown_speed_is_refused_and_lists_the_valid_ones(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["mouse", "move", "800", "400", "--speed", "warp"], FakeMouseBackend())

    assert stopped.value.code != 0
    error = capsys.readouterr().err
    assert "natural" in error and "constant" in error
