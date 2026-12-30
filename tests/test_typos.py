from pathlib import Path

import pytest

from ghostcrawler import FakeKeyboardBackend, FakeMouseBackend, KeyboardSettings, TypeAction, Window, perform
from ghostcrawler.cli import main


class TypingDesk(FakeKeyboardBackend):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.expected = text
        self.events: list[str] = []

    def type_character(self, character: str) -> None:
        if character in "\n\t":
            assert "".join(self.typed) == self.expected[:len(self.typed)]
        self.events.append(character)
        super().type_character(character)

    def press_chord(self, keys: tuple[str, ...]) -> None:
        assert keys == ("backspace",)
        self.events.append("backspace")
        super().press_chord(keys)


@pytest.mark.parametrize("rate", [0, 1, 10, 50, 100])
def test_every_mistake_is_corrected_before_leaving_a_field(rate: int) -> None:
    text = "AaBz! 12 café 🙂\nQuIt\tlast word."
    for seed in range(40):
        keyboard = TypingDesk(text)
        action = TypeAction(text=text, typos=rate, seed=seed)
        result = perform(action, FakeMouseBackend(), keyboard=keyboard)
        assert result.ok and result.typed_characters == len(text)
        assert "".join(keyboard.typed) == text
        if rate == 0:
            assert keyboard.events == list(text)
        if rate == 100:
            assert keyboard.events[0] in ("Q", "W", "S", "Z", "X")
            assert "backspace" in keyboard.events


def test_a_seed_repeats_the_mistakes_and_their_pauses() -> None:
    text = "a" * 5000
    action = TypeAction(text=text, typos=10, gap_variation=0, seed=7)
    runs = []
    for _ in range(2):
        mouse, keyboard = FakeMouseBackend(), TypingDesk(text)
        assert perform(action, mouse, keyboard=keyboard).ok
        assert "".join(keyboard.typed) == text
        assert set(keyboard.events) <= {"a", "q", "w", "s", "z", "x", "backspace"}
        mistakes = sum(letter not in ("a", "backspace") for letter in keyboard.events)
        assert mistakes == pytest.approx(500, rel=0.1)
        assert len(mouse.calls) == len(keyboard.events) - 1
        assert sum(float(gap) for _, gap in mouse.calls if isinstance(gap, float)) == pytest.approx(
            (len(text) - 1) * 0.15
        )
        runs.append((keyboard.events, mouse.calls))
    assert runs[0] == runs[1]


def test_saved_typo_rate_and_action_file_override(tmp_path: Path) -> None:
    assert main(["settings", "set", "keyboard.typos", "100"]) == 0
    keyboard = TypingDesk("abc")
    assert main(["keyboard", "type", "abc", "--seed", "1"], FakeMouseBackend(),
                keyboard=keyboard) == 0
    assert "backspace" in keyboard.events
    file = tmp_path / "type.yaml"
    file.write_text("actions:\n- type: type\n  text: abc\n  typos: 0\n")
    keyboard = TypingDesk("abc")
    assert main(["run", str(file)], FakeMouseBackend(), keyboard=keyboard) == 0
    assert keyboard.events == list("abc")
    assert main(["keyboard", "type", "abc", "--typos", "0"], FakeMouseBackend(),
                keyboard=keyboard) == 0
    assert keyboard.events == list("abcabc")


def test_a_focus_change_during_correction_never_sends_backspace_to_another_window() -> None:
    class ChangingKeyboard(TypingDesk):
        def type_character(self, character: str) -> None:
            super().type_character(character)
            self.window = Window(2, "Chat")

    keyboard = ChangingKeyboard("a")
    result = perform(TypeAction(text="a", typos=100, seed=3), FakeMouseBackend(), keyboard=keyboard)
    assert not result.ok and result.typed_characters == 0
    assert not keyboard.key_events


def test_a_typing_only_backend_refuses_requested_corrections_before_typing() -> None:
    class TypingOnly:
        def front_window(self) -> Window:
            return Window(1, "Notes")

        def type_character(self, character: str) -> None:
            pytest.fail("The Action should have been refused before typing")

    result = perform(
        TypeAction(text="abc"), FakeMouseBackend(), keyboard=TypingOnly(),
        keyboard_settings=KeyboardSettings(typos=1),
    )
    assert not result.ok and "cannot correct typos" in (result.error or "")


def test_the_pause_before_backspace_is_longer_than_the_next_gap() -> None:
    mouse = FakeMouseBackend()
    keyboard = TypingDesk("a")
    assert perform(TypeAction(text="a", typos=100, gap_variation=0, seed=7),
                   mouse, keyboard=keyboard).ok
    assert keyboard.events[1:] == ["backspace", "a"]
    before, after = [value for _, value in mouse.calls if isinstance(value, float)]
    assert before > after > 0
