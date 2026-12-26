"""Keyboard Press Actions through the same interfaces used by scripts and the CLI."""

import sys
from pathlib import Path

import pytest

from ghostcrawler import (
    FakeKeyboardBackend,
    FakeMouseBackend,
    MouseStopped,
    PressAction,
    Window,
    perform,
)
from ghostcrawler.cli import main


def test_perform_presses_in_order_and_releases_in_reverse() -> None:
    keyboard = FakeKeyboardBackend()
    result = perform(PressAction(keys="Ctrl+Shift+S"), FakeMouseBackend(), keyboard=keyboard)

    assert result.ok
    assert keyboard.key_events == [
        ("down", "ctrl"), ("down", "shift"), ("down", "s"),
        ("up", "s"), ("up", "shift"), ("up", "ctrl"),
    ]


def test_cli_press_repeats_the_whole_press() -> None:
    keyboard = FakeKeyboardBackend()

    args = ["keyboard", "press", "tab", "--times", "3"]
    assert main(args, FakeMouseBackend(), keyboard=keyboard) == 0
    assert keyboard.key_events == [("down", "tab"), ("up", "tab")] * 3


@pytest.mark.parametrize(("keys", "reason"), [
    ("ctrl+shift+escape", "Esc is reserved"),
    ("ctrl+no-such-key", "Valid keys"),
])
def test_cli_refuses_bad_keys(
    keys: str, reason: str, capsys: pytest.CaptureFixture[str]
) -> None:
    keyboard = FakeKeyboardBackend()
    assert main(["keyboard", "press", keys], FakeMouseBackend(), keyboard=keyboard) == 1
    assert reason in capsys.readouterr().err
    assert keyboard.key_events == []


def test_action_file_can_press_then_type_into_the_new_front_window(tmp_path: Path) -> None:
    class RunKeyboard(FakeKeyboardBackend):
        def press_chord(self, keys: tuple[str, ...]) -> None:
            super().press_chord(keys)
            if keys == ("win", "r"):
                self.window = Window(2, "Run")

        def type_character(self, character: str) -> None:
            assert self.window == Window(2, "Run")
            super().type_character(character)

    script = tmp_path / "run.yaml"
    script.write_text(
        "actions:\n- type: press\n  keys: win+r\n- type: type\n  text: notepad\n",
        encoding="utf-8",
    )
    keyboard = RunKeyboard()
    assert main(["run", str(script)], FakeMouseBackend(), keyboard=keyboard) == 0
    assert "".join(keyboard.typed) == "notepad"


def test_a_stop_after_a_press_prevents_more_repetitions() -> None:
    keyboard = FakeKeyboardBackend()

    class StopMouse(FakeMouseBackend):
        def escape_pressed(self) -> bool:
            return bool(keyboard.key_events)

    with pytest.raises(MouseStopped, match="Esc"):
        perform(PressAction(keys="tab", times=3), StopMouse(), keyboard=keyboard)
    assert keyboard.key_events == [("down", "tab"), ("up", "tab")]


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 SendInput adapter")
@pytest.mark.parametrize(("accepted", "release"), [
    (0, []), (1, [0x11]), (2, [0x53, 0x11]), (3, [0x11]),
])
def test_windows_releases_only_the_keys_left_down_after_a_short_send(
    monkeypatch: pytest.MonkeyPatch, accepted: int, release: list[int]
) -> None:
    import ctypes

    from ghostcrawler.windows import INPUT
    from ghostcrawler.windows_keyboard import KEYEVENTF_KEYUP, WindowsKeyboardBackend, user32

    batches: list[list[tuple[int, int]]] = []

    def send(length: int, batch: ctypes.Array[INPUT], _size: int) -> int:
        batches.append([(entry.ki.wVk, entry.ki.dwFlags) for entry in batch])
        return accepted if len(batches) == 1 else length

    monkeypatch.setattr(user32, "SendInput", send)
    result = perform(
        PressAction(keys="ctrl+s"), FakeMouseBackend(), keyboard=WindowsKeyboardBackend()
    )

    assert not result.ok and "Windows did not accept the shortcut" in (result.error or "")
    assert batches[0] == [(0x11, 0), (0x53, 0), (0x53, KEYEVENTF_KEYUP), (0x11, KEYEVENTF_KEYUP)]
    cleanup = [(key, KEYEVENTF_KEYUP) for key in release]
    assert batches[1:] == ([cleanup] if cleanup else [])
