import sys

import pytest

from ghostcrawler import FakeMouseBackend, Monitor, MoveAction, Point, perform
from ghostcrawler.cli import main


def test_position_prints_the_pointer_coordinates(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["mouse", "position"], FakeMouseBackend(start=Point(-12, 345)))

    assert exit_code == 0
    assert capsys.readouterr().out == "-12 345\n"


def test_move_does_the_same_as_performing_the_action() -> None:
    from_cli, from_python = FakeMouseBackend(), FakeMouseBackend()

    exit_code = main(["mouse", "move", "800", "400"], from_cli)
    perform(MoveAction(x=800, y=400), from_python)

    assert exit_code == 0
    assert from_cli.moves == from_python.moves == [Point(800, 400)]


def test_move_accepts_negative_coordinates() -> None:
    mouse = FakeMouseBackend(monitors=[Monitor(-1920, -200, 0, 880)])

    assert main(["mouse", "move", "-100", "-50"], mouse) == 0
    assert mouse.position() == Point(-100, -50)


def test_refused_move_explains_itself_and_fails(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["mouse", "move", "5000", "400"], FakeMouseBackend())

    output = capsys.readouterr()
    assert exit_code == 1
    assert output.out == ""
    assert "(5000, 400) is not on any monitor" in output.err


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has a real mouse")
@pytest.mark.parametrize("command", [["position"], ["move", "800", "400"]])
def test_other_systems_get_a_clear_error(
    command: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["mouse", *command]) == 1
    assert "only works on Windows" in capsys.readouterr().err
