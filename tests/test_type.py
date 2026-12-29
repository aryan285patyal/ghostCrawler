import io
import json
import time
import traceback
from pathlib import Path

import pytest
from pydantic import ValidationError

from ghostcrawler import (
    Action,
    ActionResult,
    ClickAction,
    FakeKeyboardBackend,
    FakeMouseBackend,
    KeyboardSettings,
    MouseStopped,
    Point,
    TypeAction,
    Window,
    perform,
    perform_all,
)
from ghostcrawler.action_file import ActionFileError, read_actions
from ghostcrawler.backend import StopCheck
from ghostcrawler.cli import main

SECRET = "pa55wörd"
SLOW = KeyboardSettings(words_per_minute=120, gap_variation=0, typos=0)  # 0.1 seconds per character.


def waits(mouse: FakeMouseBackend) -> list[float]:
    assert {name for name, _ in mouse.calls} <= {"wait"}
    return [seconds for _, seconds in mouse.calls if isinstance(seconds, (int, float))]


def test_text_is_typed_one_character_at_a_time_at_a_steady_speed() -> None:
    mouse, keyboard = FakeMouseBackend(), FakeKeyboardBackend()

    result = perform(TypeAction(text="Héy 🙂"), mouse, keyboard=keyboard, keyboard_settings=SLOW)

    assert result.ok and result.typed_characters == 5
    assert keyboard.typed == list("Héy 🙂")
    assert waits(mouse) == pytest.approx([0.1] * 4)


def test_the_speed_can_come_from_the_action() -> None:
    mouse = FakeMouseBackend()

    perform(TypeAction(text="ab", words_per_minute=12, typos=0), mouse, keyboard=FakeKeyboardBackend())

    assert waits(mouse) == pytest.approx([1])


def test_the_total_time_matches_the_speed() -> None:
    class SleepingMouse(FakeMouseBackend):
        def wait(self, seconds: float, check: StopCheck) -> None:
            time.sleep(seconds + 0.002)  # Computers always wake up a little late.

    action = TypeAction(text="x" * 101, words_per_minute=1200)

    result = perform(action, SleepingMouse(), keyboard=FakeKeyboardBackend())

    assert result.duration_s == pytest.approx(1, rel=0.05)


def test_every_kind_of_line_end_presses_enter_once() -> None:
    keyboard = FakeKeyboardBackend()

    perform(TypeAction(text="a\r\nb\rc\nd\te"), FakeMouseBackend(), keyboard=keyboard)

    assert keyboard.typed == list("a\nb\nc\nd\te")


@pytest.mark.parametrize("text", ["", "a\x1b", "\x00", "a\x08", "\x7f", "\x9b", "\ud83d"])
def test_text_that_cannot_be_typed_is_refused(text: str) -> None:
    with pytest.raises(ValidationError):
        TypeAction(text=text)


def test_waits_come_before_and_after() -> None:
    mouse, keyboard = FakeMouseBackend(), FakeKeyboardBackend()
    settings = KeyboardSettings(wait_before_s=3, wait_after_s=9)

    result = perform(
        TypeAction(text="a", wait_after_s=2), mouse, keyboard=keyboard, keyboard_settings=settings
    )

    assert result.ok
    assert mouse.calls == [("wait", 3), ("wait", 2)]


class BusyDesk(FakeMouseBackend):
    """Something happens during one of the waits."""

    def __init__(self, keyboard: FakeKeyboardBackend, wait: int, event: str) -> None:
        super().__init__(start=Point(500, 500))
        self.keyboard, self.happens_at, self.event = keyboard, wait, event
        self.escape = False

    def wait(self, seconds: float, check: StopCheck) -> None:
        self.calls.append(("wait", seconds))
        if len(self.calls) == self.happens_at:
            if self.event == "escape":
                self.escape = True
            elif self.event == "hand":
                self._position = Point(600, 500)
            elif self.event == "window":
                self.keyboard.window = Window(2, "Chat")
            elif self.event == "chinese":
                self.keyboard.window = Window(2, "微信 🙂")
            elif self.event == "title":
                self.keyboard.window = Window(1, "*Notes")
            else:
                self.keyboard.window = None
        check()

    def escape_pressed(self) -> bool:
        return self.escape


@pytest.mark.parametrize(
    ("event", "reason"), [("escape", "Esc was pressed"), ("hand", "moved by hand")]
)
def test_the_user_can_stop_typing(event: str, reason: str) -> None:
    keyboard = FakeKeyboardBackend()

    with pytest.raises(MouseStopped, match=reason):
        perform(TypeAction(text="abcdef", typos=0), BusyDesk(keyboard, 3, event), keyboard=keyboard)
    assert keyboard.typed == list("abc")


@pytest.mark.parametrize(
    ("event", "error"),
    [
        ("window", 'Typed only 3 of 6 characters, because the window "Chat" came to the front'),
        ("nothing", "Typed only 3 of 6 characters, because no window is in front any more"),
    ],
)
def test_nothing_is_typed_into_another_window(event: str, error: str) -> None:
    keyboard = FakeKeyboardBackend()

    result = perform(TypeAction(text="abcdef", typos=0), BusyDesk(keyboard, 3, event), keyboard=keyboard)

    assert (result.ok, result.error, result.typed_characters) == (False, error, 3)
    assert keyboard.typed == list("abc")


def test_a_window_may_change_its_title() -> None:
    keyboard = FakeKeyboardBackend()

    assert perform(TypeAction(text="abcd"), BusyDesk(keyboard, 2, "title"), keyboard=keyboard).ok


def test_the_window_can_be_chosen_during_the_first_wait() -> None:
    keyboard = FakeKeyboardBackend()
    action = TypeAction(text="abc", wait_before_s=3)

    assert perform(action, BusyDesk(keyboard, 1, "window"), keyboard=keyboard).ok
    assert perform(action, BusyDesk(keyboard, 1, "hand"), keyboard=keyboard).ok


def test_typing_with_no_window_in_front_fails() -> None:
    keyboard = FakeKeyboardBackend()
    keyboard.window = None

    result = perform(TypeAction(text="abc"), FakeMouseBackend(), keyboard=keyboard)

    assert result.error == "No window is in front to type into"
    assert keyboard.typed == []


def test_input_that_windows_refuses_is_reported() -> None:
    class RefusedKeyboard(FakeKeyboardBackend):
        def type_character(self, character: str) -> None:
            if len(self.typed) == 2:
                raise OSError("input refused")
            super().type_character(character)

    result = perform(TypeAction(text=SECRET, typos=0), FakeMouseBackend(), keyboard=RefusedKeyboard())

    assert (result.ok, result.error, result.typed_characters) == (False, "input refused", 2)


def test_typing_between_mouse_actions() -> None:
    mouse, keyboard = FakeMouseBackend(), FakeKeyboardBackend()
    actions: list[Action] = [ClickAction(), TypeAction(text="a"), ClickAction(button="right")]

    results = list(perform_all(actions, mouse, keyboard=keyboard))

    assert [(result.ok, result.typed_characters) for result in results] == [
        (True, 0),
        (True, 1),
        (True, 0),
    ]
    assert keyboard.typed == ["a"]


def test_the_command_types(capsys: pytest.CaptureFixture[str]) -> None:
    mouse, keyboard = FakeMouseBackend(), FakeKeyboardBackend()
    options = ["--speed", "12", "--variation", "0", "--typos", "0",
               "--wait-before", "3", "--wait-after", "2"]

    assert main(["keyboard", "type", SECRET, *options], mouse, keyboard=keyboard) == 0
    assert "".join(keyboard.typed) == SECRET
    assert waits(mouse) == pytest.approx([3, *[1] * 7, 2])
    assert capsys.readouterr().out == "Typed 8 characters\n"


@pytest.mark.parametrize("end", ["", "\n", "\r\n"])
def test_text_can_be_piped_in(monkeypatch: pytest.MonkeyPatch, end: str) -> None:
    keyboard = FakeKeyboardBackend()
    piped = io.TextIOWrapper(io.BytesIO(f"\ufeffone\r\n{SECRET}{end}".encode()))
    monkeypatch.setattr("sys.stdin", piped)

    assert main(["keyboard", "type", "-"], FakeMouseBackend(), keyboard=keyboard) == 0
    assert "".join(keyboard.typed) == f"one\n{SECRET}"


def test_piped_text_that_is_not_utf_8_is_explained(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b"caf\xe9")))

    assert main(["keyboard", "type", "-"], FakeMouseBackend()) == 1
    assert "UTF-8" in capsys.readouterr().err


@pytest.mark.parametrize("as_json", [True, False])
@pytest.mark.parametrize("event", ["none", "escape", "window"])
def test_what_is_typed_is_never_shown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], as_json: bool, event: str
) -> None:
    keyboard = FakeKeyboardBackend()
    file = tmp_path / "actions.json"
    file.write_text(json.dumps({"actions": [{"type": "type", "text": SECRET, "typos": 0}]}))

    main(
        ["run", str(file), *["--json"] * as_json],
        BusyDesk(keyboard, 3 if event != "none" else 99, event),
        keyboard=keyboard,
    )

    output = capsys.readouterr()
    assert output.out + output.err
    assert SECRET[:3] not in output.out + output.err
    if as_json and event != "escape":
        result = ActionResult.model_validate_json(output.out)
        assert result.typed_characters == (8 if event == "none" else 3)
    assert SECRET not in repr(TypeAction(text=SECRET))


def test_a_mistake_never_shows_the_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "actions.json"
    file.write_text(json.dumps({"actions": [{"type": "type", "text": SECRET + "\x1b"}]}))

    assert main(["run", str(file)], FakeMouseBackend()) == 1
    assert main(["keyboard", "type", SECRET + "\x1b"], FakeMouseBackend()) == 1
    error = capsys.readouterr().err
    assert "Action 1: text: " in error and SECRET not in error


@pytest.mark.parametrize("text", ["*hunter2", "!hunter2 x", "!!hunter2 x"])
def test_text_without_its_quotes_is_not_shown(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    contents = f"actions:\n  - type: type\n    text: {text}\n"
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(contents.encode())))

    assert main(["run", "-"], FakeMouseBackend()) == 1
    error = capsys.readouterr().err
    assert "Line 3" in error and "quotes" in error
    assert "hunter" not in error


def test_a_traceback_never_shows_the_text() -> None:
    with pytest.raises(ValidationError) as refused:
        TypeAction(text=SECRET + "\x1b")
    assert SECRET not in str(refused.value)

    text = json.dumps({"actions": [{"type": "type", "text": SECRET + "\x1b"}]})
    with pytest.raises(ActionFileError) as mistake:
        read_actions(text)
    assert SECRET not in "".join(traceback.format_exception(mistake.value))

    unquoted = "actions: [{type: type, text: *hunter2}]"
    with pytest.raises(ActionFileError) as mistake:
        read_actions(unquoted)
    assert "hunter2" not in "".join(traceback.format_exception(mistake.value))


def test_a_text_can_start_with_a_dash() -> None:
    keyboard = FakeKeyboardBackend()

    assert main(["keyboard", "type", "-hello world"], FakeMouseBackend(), keyboard=keyboard) == 0
    assert main(["keyboard", "type", "--", "--x"], FakeMouseBackend(), keyboard=keyboard) == 0
    assert "".join(keyboard.typed) == "-hello world--x"


def test_text_of_several_words_needs_quotes(capsys: pytest.CaptureFixture[str]) -> None:
    keyboard = FakeKeyboardBackend()

    assert main(["keyboard", "type", "hunter1", "hunter2"], FakeMouseBackend(), None, keyboard) == 1
    assert capsys.readouterr().err == "Error: Put quotes around the text\n"
    assert keyboard.typed == []


def test_a_saved_speed_is_used_until_an_option_beats_it() -> None:
    assert main(["settings", "set", "keyboard.typos", "0"]) == 0
    assert main(["settings", "set", "keyboard.words_per_minute", "120"]) == 0
    saved, chosen = FakeMouseBackend(), FakeMouseBackend()

    main(["keyboard", "type", "ab"], saved, keyboard=FakeKeyboardBackend())
    main(["keyboard", "type", "ab", "--speed", "12"], chosen, keyboard=FakeKeyboardBackend())

    assert waits(saved) == pytest.approx([0.1])
    assert waits(chosen) == pytest.approx([1])


def test_mouse_and_keyboard_settings_are_kept_apart(capsys: pytest.CaptureFixture[str]) -> None:
    main(["settings", "set", "mouse.wait_before_s", "5"])
    main(["settings", "set", "keyboard.wait_before_s", "2"])
    mouse = FakeMouseBackend()

    main(["keyboard", "type", "a"], mouse, keyboard=FakeKeyboardBackend())
    capsys.readouterr()
    main(["settings", "show"])

    assert mouse.calls == [("wait", 2)]
    lines = [line.split() for line in capsys.readouterr().out.splitlines()]
    assert ["mouse.wait_before_s", "5", "saved"] in lines
    assert ["keyboard.wait_before_s", "2", "saved"] in lines
    assert ["keyboard.words_per_minute", "80", "default"] in lines


def test_a_window_title_can_be_shown_on_any_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    keyboard = FakeKeyboardBackend()
    old_terminal = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr("sys.stdout", old_terminal)
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(ACTIONS.encode())))
    desk = BusyDesk(keyboard, 1, "chinese")

    assert main(["run", "-", "--json"], desk, keyboard=keyboard) == 1
    old_terminal.flush()
    printed = old_terminal.buffer.getvalue().decode("cp1252")
    assert "微信" in (ActionResult.model_validate_json(printed).error or "")


ACTIONS = '{"actions": [{"type": "type", "text": "abc"}]}'
