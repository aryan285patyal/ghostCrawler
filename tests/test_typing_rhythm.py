from pathlib import Path
from statistics import mean

import pytest

from ghostcrawler import FakeKeyboardBackend, FakeMouseBackend, TypeAction, perform
from ghostcrawler.cli import main


def gaps(action: TypeAction) -> list[float]:
    mouse = FakeMouseBackend()
    assert perform(action, mouse, keyboard=FakeKeyboardBackend()).ok
    return [value for name, value in mouse.calls if name == "wait" and isinstance(value, float)]


def test_typing_has_a_repeatable_rhythm_at_the_requested_speed() -> None:
    text = "abc def. gh\n" * 250
    action = TypeAction(text=text, words_per_minute=80, gap_variation=0.35, seed=17, typos=0)
    timing = gaps(action)
    assert timing == gaps(action)
    assert timing != gaps(action.model_copy(update={"seed": 18}))
    assert min(timing) > 0
    assert mean(timing) == pytest.approx(0.15, rel=0.1)
    inside = [gap for letter, gap in zip(text, timing) if letter.isalpha()]
    words = [gap for i, gap in enumerate(timing) if text[i] == " " and text[i - 1] != "."]
    sentences = [gap for letter, gap in zip(text, timing) if letter in ".\n"]
    assert mean(inside) < mean(words) < mean(sentences)
    assert gaps(TypeAction(text="Hi. Yes", gap_variation=0, typos=0)) == pytest.approx([0.15] * 6)


def test_saved_variation_and_action_file_overrides(tmp_path: Path) -> None:
    assert main(["settings", "set", "keyboard.gap_variation", "0"]) == 0
    assert main(["settings", "set", "keyboard.typos", "0"]) == 0
    mouse = FakeMouseBackend()
    keyboard = FakeKeyboardBackend()
    assert main(["keyboard", "type", "abc", "--seed", "4"], mouse, keyboard=keyboard) == 0
    assert mouse.calls == [("wait", 0.15)] * 2
    file = tmp_path / "type.yaml"
    file.write_text("actions:\n- type: type\n  text: abc\n  gap_variation: 0.5\n  seed: 4\n")
    mouse.calls.clear()
    assert main(["run", str(file)], mouse, keyboard=keyboard) == 0
    assert mouse.calls[0] != mouse.calls[1]
    expected = mouse.calls.copy()
    mouse.calls.clear()
    assert main(["keyboard", "type", "abc", "--variation", "0.5", "--seed", "4"],
                mouse, keyboard=keyboard) == 0
    assert mouse.calls == expected
