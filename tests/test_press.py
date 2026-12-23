import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ghostcrawler import (
    Action,
    FakeKeyboardBackend,
    FakeMouseBackend,
    KeyboardSettings,
    MouseStopped,
    PressAction,
    TypeAction,
    perform,
    perform_all,
    write_actions,
)
from ghostcrawler.action_file import read_actions
from ghostcrawler.backend import StopCheck
from ghostcrawler.cli import main
from ghostcrawler.keys import KEY_CODES


def press_and_release(*keys: str) -> list[tuple[str, tuple[str, ...]]]:
    return [("press", keys), ("release", keys)]


@pytest.mark.parametrize(
    ("keys", "pressed"),
    [
        ("enter", ("enter",)),
        ("ctrl+s", ("ctrl", "s")),
        ("Ctrl + Shift + S", ("ctrl", "shift", "s")),
        ("win", ("win",)),
        ("alt+shift", ("alt", "shift")),
        ("f12", ("f12",)),
        ("7", ("7",)),
        ("?", ("?",)),
        ("+", ("+",)),
        ("ctrl++", ("ctrl", "+")),
        ("ctrl + +", ("ctrl", "+")),
        ("ctrl+-", ("ctrl", "-")),
    ],
)
def test_keys_are_pressed_and_released(keys: str, pressed: tuple[str, ...]) -> None:
    mouse, keyboard = FakeMouseBackend(), FakeKeyboardBackend()

    result = perform(PressAction(keys=keys), mouse, keyboard=keyboard)

    assert result.ok, result.error
    assert keyboard.pressed == press_and_release(*pressed)
    assert mouse.calls == [("wait", 0.05)]


def test_a_repeated_key_is_pressed_at_the_typing_speed() -> None:
    mouse, keyboard = FakeMouseBackend(), FakeKeyboardBackend()
    settings = KeyboardSettings(words_per_minute=120)  # 0.1 seconds for each.

    perform(PressAction(keys="tab", times=3), mouse, keyboard=keyboard, keyboard_settings=settings)

    assert keyboard.pressed == press_and_release("tab") * 3
    seconds = [value for _, value in mouse.calls]
    assert seconds == pytest.approx([0.05] * 5)


@pytest.mark.parametrize("keys", ["esc", "Escape", "ctrl+shift+esc", "ctrl+escape", "esc+a"])
def test_esc_is_refused_with_the_reason(keys: str) -> None:
    with pytest.raises(ValidationError, match="only ever means that you want to stop"):
        PressAction(keys=keys)


@pytest.mark.parametrize(
    ("keys", "reason"),
    [
        ("entr", 'no key called "entr".*enter, tab'),
        ("é", 'no key called "é"'),
        ("", 'no key called ""'),
        ("ctrl+", 'no key called ""'),
        ("a+b", "ctrl, shift, alt and win"),
        ("s+ctrl", "ctrl, shift, alt and win"),
        ("ctrl+ctrl+s", "twice"),
    ],
)
def test_other_mistakes_are_explained(keys: str, reason: str) -> None:
    with pytest.raises(ValidationError, match=reason):
        PressAction(keys=keys)


@pytest.mark.parametrize("times", [0, -1, 1001, True])
def test_the_number_of_times_must_make_sense(times: int) -> None:
    with pytest.raises(ValidationError):
        PressAction(keys="tab", times=times)


def test_the_same_shortcut_is_equal_however_it_is_written() -> None:
    assert PressAction(keys="Ctrl + S") == PressAction(keys="ctrl+s")
    assert PressAction(keys="Ctrl + S").keys == "ctrl+s"


class InterruptedMouse(FakeMouseBackend):
    """Something happens while the keys are down."""

    def __init__(self, failure: BaseException | None) -> None:
        super().__init__()
        self.failure = failure
        self.escape = False

    def wait(self, seconds: float, check: StopCheck) -> None:
        if self.failure:
            raise self.failure
        self.escape = True
        check()

    def escape_pressed(self) -> bool:
        return self.escape


@pytest.mark.parametrize(
    ("failure", "raised"), [(None, MouseStopped), (KeyboardInterrupt(), KeyboardInterrupt)]
)
def test_the_keys_are_released_after_a_stop(
    failure: BaseException | None, raised: type[BaseException]
) -> None:
    keyboard = FakeKeyboardBackend()

    with pytest.raises(raised):
        perform(PressAction(keys="ctrl+s", times=5), InterruptedMouse(failure), keyboard=keyboard)

    assert keyboard.pressed == press_and_release("ctrl", "s")


def test_the_keys_are_released_after_an_error() -> None:
    keyboard = FakeKeyboardBackend()

    result = perform(
        PressAction(keys="ctrl+s"), InterruptedMouse(OSError("gone")), keyboard=keyboard
    )

    assert (result.ok, result.error) == (False, "gone")
    assert keyboard.pressed == press_and_release("ctrl", "s")


def test_keys_that_cannot_be_released_are_reported() -> None:
    class StuckKeyboard(FakeKeyboardBackend):
        def release(self, keys: tuple[str, ...]) -> None:
            raise OSError("input refused")

    result = perform(PressAction(keys="ctrl+s"), FakeMouseBackend(), keyboard=StuckKeyboard())

    assert result.error == "ctrl+s may still be pressed: input refused"


def test_a_shortcut_may_open_a_window_to_type_into() -> None:
    from ghostcrawler import Window

    class RunBox(FakeKeyboardBackend):
        def press(self, keys: tuple[str, ...]) -> None:
            super().press(keys)
            self.window = Window(2, "Run")

    keyboard = RunBox()
    actions: list[Action] = [PressAction(keys="win+r"), TypeAction(text="ab")]

    results = list(perform_all(actions, FakeMouseBackend(), keyboard=keyboard))

    assert [result.error for result in results] == [None, None]
    assert keyboard.typed == ["a", "b"]


def test_the_command(capsys: pytest.CaptureFixture[str]) -> None:
    mouse, keyboard = FakeMouseBackend(), FakeKeyboardBackend()

    command = ["keyboard", "press", "Tab", "--times", "2", "--wait-before", "3"]
    assert main(command, mouse, keyboard=keyboard) == 0
    assert main(["keyboard", "press", "ctrl+s"], mouse, keyboard=keyboard) == 0

    assert keyboard.pressed == press_and_release("tab") * 2 + press_and_release("ctrl", "s")
    assert mouse.calls[0] == ("wait", 3)
    assert capsys.readouterr().out == "Pressed tab 2 times\nPressed ctrl+s\n"


def test_the_command_explains_a_mistake(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["keyboard", "press", "esc"], FakeMouseBackend()) == 1
    assert capsys.readouterr().err.startswith("Error: keys: Esc only ever means")


def test_in_an_action_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    keyboard = FakeKeyboardBackend()
    file = tmp_path / "actions.json"
    file.write_text(json.dumps({"actions": [{"type": "press", "keys": "tab", "times": 3}]}))

    assert main(["run", str(file)], FakeMouseBackend(), keyboard=keyboard) == 0
    assert keyboard.pressed == press_and_release("tab") * 3
    assert capsys.readouterr().out == "1. Pressed tab 3 times\n"


def test_esc_has_no_code() -> None:
    assert 0x1B not in KEY_CODES.values()


def test_a_digit_needs_no_quotes_in_an_action_file(tmp_path: Path) -> None:
    file = tmp_path / "actions.yaml"
    file.write_text("actions:\n  - {type: press, keys: 7}\n")
    keyboard = FakeKeyboardBackend()

    assert main(["run", str(file)], FakeMouseBackend(), keyboard=keyboard) == 0
    assert keyboard.pressed == press_and_release("7")


def test_presses_can_be_written_to_an_action_file() -> None:
    actions: list[Action] = [PressAction(keys="7", times=2), PressAction(keys="ctrl+,")]

    assert read_actions(write_actions(actions)) == actions
