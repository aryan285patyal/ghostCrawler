import sys
import time

import pytest

from ghostcrawler import Area, ClickAction, FakeMouseBackend, MoveAction, Point, perform
from ghostcrawler.cli import main
from ghostcrawler.backend import StopCheck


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


def test_jitter_and_curve_options_reach_the_move() -> None:
    def widest(*options: str) -> float:
        mouse = FakeMouseBackend(start=Point(0, 0))
        assert main(["mouse", "move", "1000", "500", "--duration", "0.2", *options], mouse) == 0
        return max(abs(point.y * 2 - point.x) / 5**0.5 for point in mouse.moves)

    assert widest("--curve", "0", "--jitter", "0") <= 1
    assert widest("--curve", "0.2", "--jitter", "0", "--seed", "4") > 10
    assert widest("--curve", "0", "--jitter", "30", "--jitter-spacing", "60", "--seed", "4") > 10


def test_speed_option_reaches_the_move() -> None:
    def early_share(speed: str) -> float:
        mouse = FakeMouseBackend()
        options = ["--speed", speed, "--duration", "0.4", "--curve", "0"]
        assert main(["mouse", "move", "1000", "0", *options], mouse) == 0
        # The share of updates spent in the first tenth of the way.
        return sum(point.x < 100 for point in mouse.moves) / len(mouse.moves)

    assert early_share("natural") > 1.4 * early_share("constant")


def test_unknown_speed_is_refused_and_lists_the_valid_ones(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["mouse", "move", "800", "400", "--speed", "warp"], FakeMouseBackend())

    assert stopped.value.code != 0
    error = capsys.readouterr().err
    assert "natural" in error and "constant" in error


def test_click_command_does_the_same_as_performing_the_action(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from_cli, from_python = FakeMouseBackend(), FakeMouseBackend()

    options = ["--button", "right", "--click-hold", "0.3", "--duration", "0"]
    exit_code = main(["mouse", "click", "800", "400", *options], from_cli)
    perform(ClickAction(x=800, y=400, button="right", click_hold_s=0.3, duration_s=0), from_python)

    assert exit_code == 0
    assert from_cli.calls == from_python.calls
    assert capsys.readouterr().out == "Clicked right at (800, 400)\n"


def test_click_without_a_point_clicks_where_the_pointer_is(
    capsys: pytest.CaptureFixture[str],
) -> None:
    mouse = FakeMouseBackend(start=Point(-7, 9))

    assert main(["mouse", "click"], mouse) == 0
    assert [name for name, _ in mouse.calls] == ["press", "wait", "release"]
    assert capsys.readouterr().out == "Clicked left at (-7, 9)\n"


def test_click_with_half_a_point_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    mouse = FakeMouseBackend()

    assert main(["mouse", "click", "800"], mouse) == 1
    assert capsys.readouterr().err == "Error: x and y must be given together\n"
    assert mouse.calls == []


def test_hold_command_holds_the_button(capsys: pytest.CaptureFixture[str]) -> None:
    mouse = FakeMouseBackend(start=Point(5, 6))

    assert main(["mouse", "hold", "--button", "right", "--for", "2"], mouse) == 0
    assert mouse.calls == [("press", "right"), ("wait", 2), ("release", "right")]
    assert capsys.readouterr().out == "Held right at (5, 6) for 2 seconds\n"


def test_hold_command_needs_a_time() -> None:
    with pytest.raises(SystemExit):
        main(["mouse", "hold"], FakeMouseBackend())


def test_move_command_can_hold_a_button(capsys: pytest.CaptureFixture[str]) -> None:
    mouse = FakeMouseBackend()

    assert main(["mouse", "move", "8", "9", "--duration", "0", "--hold", "left"], mouse) == 0
    assert mouse.calls == [("press", "left"), ("move", Point(8, 9)), ("release", "left")]
    assert capsys.readouterr().out == "Moved from (0, 0) to (8, 9) holding left\n"


def test_ctrl_c_stops_a_command_without_a_traceback(capsys: pytest.CaptureFixture[str]) -> None:
    class InterruptedMouse(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            raise KeyboardInterrupt

    mouse = InterruptedMouse()

    assert main(["mouse", "hold", "--for", "2"], mouse) == 1
    assert capsys.readouterr().err == "Error: Stopped\n"
    assert mouse.calls[-1] == ("release", "left")


@pytest.mark.parametrize("command", ["move 8 9 --duration 0", "click", "hold --for 3"])
def test_every_action_command_can_wait(command: str) -> None:
    mouse = FakeMouseBackend()

    arguments = ["mouse", *command.split(), "--wait-before", "2", "--wait-after", "1"]

    assert main(arguments, mouse) == 0
    assert mouse.calls[0] == ("wait", 2)
    assert mouse.calls[-1] == ("wait", 1)


def test_a_move_command_traces_a_figure() -> None:
    mouse = FakeMouseBackend(start=Point(100, 500))
    options = "--duration 0.3 --curve 0 --jitter 0 --figure circle --figure-size 200 --figure-at 0.5"

    assert main(["mouse", "move", "1100", "500", *options.split()], mouse) == 0
    assert max(at.y for at in mouse.moves) > 650
    assert mouse.moves[-1] == Point(1100, 500)
