import io
import json
import sys
from pathlib import Path

import pytest

from ghostcrawler import (
    Action,
    ActionError,
    ActionResult,
    ClickAction,
    FakeMouseBackend,
    HoldAction,
    MoveAction,
    Point,
    perform,
    perform_all,
)
from ghostcrawler.cli import main
from ghostcrawler.backend import StopCheck

EXAMPLES = Path(__file__).parent.parent / "examples"
THREE_MOVES = """
actions:
  - {type: move, x: 10, y: 20, duration_s: 0}
  - {type: move, x: 30, y: 40, duration_s: 0}
  - {type: move, x: 50, y: 60, duration_s: 0}
"""


@pytest.fixture
def three_moves(tmp_path: Path) -> str:
    return write(tmp_path, THREE_MOVES)


def write(folder: Path, text: str) -> str:
    file = folder / "actions.yaml"
    file.write_text(text, encoding="utf-8")
    return str(file)


def test_actions_run_in_order(three_moves: str, capsys: pytest.CaptureFixture[str]) -> None:
    mouse = FakeMouseBackend()

    assert main(["run", three_moves], mouse) == 0
    assert mouse.moves == [Point(10, 20), Point(30, 40), Point(50, 60)]
    assert capsys.readouterr().out.splitlines() == [
        "1. Moved from (0, 0) to (10, 20)",
        "2. Moved from (10, 20) to (30, 40)",
        "3. Moved from (30, 40) to (50, 60)",
    ]


@pytest.mark.parametrize(
    ("command", "action"),
    [
        ("move 800 400 --duration 0 --hold left", MoveAction(x=800, y=400, duration_s=0, hold="left")),
        (
            "click 800 400 --duration 0 --button right --click-hold 0.3",
            ClickAction(x=800, y=400, duration_s=0, button="right", click_hold_s=0.3),
        ),
        ("hold --button right --for 2", HoldAction(button="right", hold_s=2)),
    ],
)
def test_an_action_does_the_same_however_it_is_given(
    tmp_path: Path, command: str, action: Action
) -> None:
    from_command, from_file, from_python = (FakeMouseBackend() for _ in range(3))
    fields = action.model_dump(exclude_none=True)

    main(["mouse", *command.split()], from_command)
    main(["run", write(tmp_path, json.dumps({"actions": [fields]}))], from_file)
    perform(action, from_python)

    assert from_python.calls
    assert from_command.calls == from_file.calls == from_python.calls


def test_json_can_be_piped_in_and_out(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sent = {"actions": [{"type": "move", "x": 5, "y": 6, "duration_s": 0}, {"type": "click"}]}
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(sent).encode())))

    assert main(["run", "-", "--json"], FakeMouseBackend()) == 0
    lines = capsys.readouterr().out.splitlines()
    results = [ActionResult.model_validate_json(line) for line in lines]
    assert [(result.ok, result.end) for result in results] == [(True, Point(5, 6))] * 2


@pytest.mark.parametrize(
    ("last", "message"),
    [
        ("{type: move, x: 1, y: up}", "Action 2: y: Input should be a valid integer"),
        ("{type: click, x: 80000, y: 5}", "Action 2: x, y: (80000, 5) is not on any monitor"),
    ],
)
@pytest.mark.parametrize("options", [[], ["--check"], ["--json"]])
def test_nothing_moves_if_there_is_a_mistake_anywhere(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    last: str,
    message: str,
    options: list[str],
) -> None:
    mouse = FakeMouseBackend()
    file = write(tmp_path, "actions:\n  - {type: move, x: 1, y: 2}\n  - " + last)

    assert main(["run", file, *options], mouse) == 1
    shown = capsys.readouterr()
    assert shown.err.startswith(f"Error: {message}")
    assert shown.out == ""
    assert mouse.calls == []


def test_a_failure_part_way_stops_the_run(
    three_moves: str, capsys: pytest.CaptureFixture[str]
) -> None:
    class StopsAtTheSecond(FakeMouseBackend):
        def move_to(self, target: Point) -> None:
            if target == Point(30, 40):
                raise OSError("input refused")
            super().move_to(target)

    mouse = StopsAtTheSecond()

    assert main(["run", three_moves, "--json"], mouse) == 1
    shown = capsys.readouterr()
    assert shown.err == "Error: Action 2 failed: input refused\n"
    assert [json.loads(line)["ok"] for line in shown.out.splitlines()] == [True, False]
    assert mouse.moves == [Point(10, 20)]


def test_ctrl_c_says_which_action_was_stopped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    class InterruptedMouse(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            raise KeyboardInterrupt

    mouse = InterruptedMouse()
    text = "actions: [{type: move, x: 1, y: 2, duration_s: 0}, {type: hold, hold_s: 5}]"

    assert main(["run", write(tmp_path, text)], mouse) == 1
    assert capsys.readouterr().err == "Error: Stopped during Action 2\n"
    assert mouse.calls[-1] == ("release", "left")


def test_ctrl_c_before_the_first_action(
    monkeypatch: pytest.MonkeyPatch, three_moves: str, capsys: pytest.CaptureFixture[str]
) -> None:
    def interrupted(_: Path) -> bytes:
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "read_bytes", interrupted)

    assert main(["run", three_moves], FakeMouseBackend()) == 1
    assert capsys.readouterr().err == "Error: Stopped\n"


def test_check_does_not_move(three_moves: str, capsys: pytest.CaptureFixture[str]) -> None:
    mouse = FakeMouseBackend()

    assert main(["run", three_moves, "--check"], mouse) == 0
    assert capsys.readouterr().out == "No mistakes found in 3 Actions\n"
    assert mouse.calls == []


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has a real mouse")
def test_check_works_without_a_mouse(
    three_moves: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", three_moves, "--check"]) == 0
    assert "Could not check that the targets are on a monitor" in capsys.readouterr().err


def test_a_missing_file_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", str(tmp_path / "nothing.yaml")], FakeMouseBackend()) == 1
    assert "nothing.yaml" in capsys.readouterr().err


def test_every_target_is_checked_before_the_first_action_from_python_too() -> None:
    mouse = FakeMouseBackend()
    actions = [MoveAction(x=1, y=2), MoveAction(x=99_999, y=2)]

    with pytest.raises(ActionError, match="Action 2"):
        list(perform_all(actions, mouse))
    assert mouse.calls == []


@pytest.mark.parametrize("file", sorted(EXAMPLES.iterdir()), ids=lambda file: file.name)
def test_the_examples_have_no_mistakes(file: Path) -> None:
    assert main(["run", str(file), "--check"], FakeMouseBackend()) == 0
