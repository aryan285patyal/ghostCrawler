"""Keyboard Press Actions through the same interfaces used by scripts and the CLI."""

import sys
from pathlib import Path

import pytest

from ghostcrawler import (
    App,
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeWindow,
    MouseStopped,
    PressAction,
    SwitchAction,
    TypeAction,
    Window,
    perform,
    perform_all,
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


def test_press_stops_repeating_if_the_working_window_loses_focus() -> None:
    notes = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
    browser = App("Browser", id="browser", location=r"C:\Tools\browser.exe")
    note_window = FakeWindow(notes, "My notes")
    browser_window = FakeWindow(browser, "Example page")
    apps = FakeAppsBackend([notes, browser], [note_window, browser_window])

    class FocusSwitchingKeyboard(FakeKeyboardBackend):
        def press_chord(self, keys: tuple[str, ...]) -> None:
            super().press_chord(keys)
            apps.front = browser_window

    keyboard = FocusSwitchingKeyboard()
    switched, pressed = perform_all(
        [SwitchAction(app="Notes"), PressAction(keys="tab", times=3)],
        FakeMouseBackend(),
        keyboard=keyboard,
        apps=apps,
    )
    assert switched.ok
    assert not pressed.ok and "My notes" in (pressed.error or "")
    assert keyboard.key_events == [("down", "tab"), ("up", "tab")]


def test_typing_only_backend_still_works_and_reports_unsupported_press() -> None:
    class TypingKeyboard:
        def __init__(self) -> None:
            self.typed: list[str] = []

        def type_character(self, character: str) -> None:
            self.typed.append(character)

        def front_window(self) -> Window:
            return Window(1, "Notes")

    keyboard = TypingKeyboard()
    assert perform(TypeAction(text="hi"), FakeMouseBackend(), keyboard=keyboard).ok
    result = perform(PressAction(keys="tab"), FakeMouseBackend(), keyboard=keyboard)
    assert not result.ok and "does not support Press Actions" in (result.error or "")
    assert keyboard.typed == ["h", "i"]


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


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 SendInput adapter")
def test_windows_retries_a_short_cleanup_without_pressing_keys_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ctypes

    from ghostcrawler.windows import INPUT
    from ghostcrawler.windows_keyboard import KEYEVENTF_KEYUP, WindowsKeyboardBackend, user32

    accepted = iter([2, 0, 1, 1])
    batches: list[list[tuple[int, int]]] = []

    def send(length: int, batch: ctypes.Array[INPUT], _size: int) -> int:
        batches.append([(entry.ki.wVk, entry.ki.dwFlags) for entry in batch])
        return next(accepted)

    monkeypatch.setattr(user32, "SendInput", send)
    result = perform(
        PressAction(keys="ctrl+s"), FakeMouseBackend(), keyboard=WindowsKeyboardBackend()
    )

    assert not result.ok
    both = [(0x53, KEYEVENTF_KEYUP), (0x11, KEYEVENTF_KEYUP)]
    assert batches[1:] == [both, both, [(0x11, KEYEVENTF_KEYUP)]]
