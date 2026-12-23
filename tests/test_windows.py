"""Checks what would be sent to Windows, without sending it."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("needs Windows", allow_module_level=True)

from typing import Any

from ghostcrawler import FakeMouseBackend, PressAction, perform, windows
from ghostcrawler.settings import Button

LEFT = [windows.MOUSEEVENTF_LEFTDOWN, windows.MOUSEEVENTF_LEFTUP]
RIGHT = [windows.MOUSEEVENTF_RIGHTDOWN, windows.MOUSEEVENTF_RIGHTUP]


# SendInput acts on the physical buttons, so swapping them in Windows swaps what it presses.
@pytest.mark.parametrize(
    ("button", "swapped", "sent"),
    [("left", 0, LEFT), ("right", 0, RIGHT), ("left", 1, RIGHT), ("right", 1, LEFT)],
)
def test_left_means_the_main_button_even_when_swapped(
    monkeypatch: pytest.MonkeyPatch, button: Button, swapped: int, sent: list[int]
) -> None:
    flags: list[int] = []

    class FakeUser32:
        def GetSystemMetrics(self, index: int) -> int:
            assert index == windows.SM_SWAPBUTTON
            return swapped

        def SendInput(self, count: int, event: Any, size: int) -> int:
            flags.append(event._obj.mi.dwFlags)
            return count

    mouse = windows.WindowsMouseBackend()
    monkeypatch.setattr(windows, "user32", FakeUser32())

    mouse.press(button)
    mouse.release(button)

    assert flags == sent


def test_closing_the_terminal_releases_what_is_pressed(monkeypatch: pytest.MonkeyPatch) -> None:
    flags: list[int] = []
    mouse = windows.WindowsMouseBackend()
    monkeypatch.setattr(windows, "_send", flags.append)

    mouse.press("left")
    mouse.press("right")
    mouse.release("right")
    flags.clear()

    monkeypatch.setattr(windows, "_ending", False)  # Put back to this afterwards.
    # Windows calls this when the terminal is closed or Ctrl+Break is pressed.
    assert not windows._release_before_exit(windows.CTRL_CLOSE_EVENT)
    assert not windows._release_before_exit(windows.CTRL_CLOSE_EVENT)
    assert flags == [windows.MOUSEEVENTF_LEFTUP]


def test_a_button_swap_during_a_hold_still_releases_the_pressed_button(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    flags: list[int] = []
    mouse = windows.WindowsMouseBackend()
    monkeypatch.setattr(windows, "_send", flags.append)
    monkeypatch.setattr(windows, "_buttons_are_swapped", lambda: False)
    mouse.press("left")
    monkeypatch.setattr(windows, "_buttons_are_swapped", lambda: True)
    mouse.release("left")

    assert flags == LEFT


def test_nothing_can_be_pressed_once_the_program_is_ending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    flags: list[int] = []
    mouse = windows.WindowsMouseBackend()
    monkeypatch.setattr(windows, "_send", flags.append)
    monkeypatch.setattr(windows, "_ending", False)

    windows._release_before_exit(windows.CTRL_CLOSE_EVENT)

    with pytest.raises(OSError, match="ending"):
        mouse.press("left")
    assert flags == []


def test_a_release_that_fails_does_not_stop_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[int] = []

    def refuse_left(flag: int) -> None:
        if flag == windows.MOUSEEVENTF_LEFTUP and flag not in sent:
            sent.append(flag)
            raise OSError("refused")
        sent.append(flag)

    mouse = windows.WindowsMouseBackend()
    monkeypatch.setattr(windows, "_send", refuse_left)
    mouse.press("left")
    mouse.press("right")
    sent.clear()

    windows._release_everything()
    assert windows.MOUSEEVENTF_RIGHTUP in sent

    windows._release_everything()  # The one that failed is tried again.
    assert sent.count(windows.MOUSEEVENTF_LEFTUP) == 2


def test_characters_become_the_right_key_events(monkeypatch: pytest.MonkeyPatch) -> None:
    from ghostcrawler import windows_keyboard

    sent: list[tuple[int, int, int]] = []

    class FakeUser32:
        def MapVirtualKeyW(self, key: int, kind: int) -> int:
            return key + 100

        def SendInput(self, count: int, events: Any, size: int) -> int:
            sent.extend((event.ki.wVk, event.ki.wScan, event.ki.dwFlags) for event in events)
            return count

    keyboard = windows_keyboard.WindowsKeyboardBackend()
    monkeypatch.setattr(windows_keyboard, "user32", FakeUser32())

    for character in "é🙂\n\t":
        keyboard.type_character(character)

    unicode, up = 4, 2
    assert sent == [
        *[(0, 0xE9, unicode), (0, 0xE9, unicode | up)],
        *[(0, 0xD83D, unicode), (0, 0xD83D, unicode | up)],
        *[(0, 0xDE42, unicode), (0, 0xDE42, unicode | up)],
        *[(0x0D, 0x0D + 100, 0), (0x0D, 0x0D + 100, up)],
        *[(0x09, 0x09 + 100, 0), (0x09, 0x09 + 100, up)],
    ]


def test_a_long_title_is_not_cut_inside_a_character(monkeypatch: pytest.MonkeyPatch) -> None:
    from ghostcrawler import windows_keyboard

    class FakeUser32:
        def GetForegroundWindow(self) -> int:
            return 5

        def GetWindowTextW(self, window: int, title: Any, length: int) -> int:
            title.value = "x\ud83d"  # The first half of an emoji.
            return 2

    keyboard = windows_keyboard.WindowsKeyboardBackend()
    monkeypatch.setattr(windows_keyboard, "user32", FakeUser32())

    window = keyboard.front_window()

    assert window and window.title == "x\N{REPLACEMENT CHARACTER}"


@pytest.mark.parametrize(
    ("keys", "down"),
    [
        (("ctrl", "shift", "s"), [(0x11, 0), (0x10, 0), (0x53, 0)]),
        (("left",), [(0x25, 1)]),
        (("win", "r"), [(0x5B, 1), (0x52, 0)]),
        (("ctrl", "1"), [(0x11, 0), (0x31, 0)]),
        (("1",), [(0x10, 0), (0xBF, 0)]),  # On a French layout, digits need shift.
        (("?",), [(0x10, 0), (0xBF, 0)]),  # Shift is added when the layout needs it.
        (("ctrl", "shift", "?"), [(0x11, 0), (0x10, 0), (0xBF, 0)]),
        (("ctrl", "?"), [(0x11, 0), (0x10, 0), (0xBF, 0)]),
    ],
)
def test_keys_go_down_in_order_and_up_in_reverse(
    monkeypatch: pytest.MonkeyPatch, keys: tuple[str, ...], down: list[tuple[int, int]]
) -> None:
    from ghostcrawler import windows, windows_keyboard

    sent: list[tuple[int, int]] = []

    class FakeUser32:
        def MapVirtualKeyW(self, key: int, kind: int) -> int:
            return key + 100

        def GetForegroundWindow(self) -> int:
            return 5

        def GetWindowThreadProcessId(self, window: int, process: None) -> int:
            return 6

        def GetKeyboardLayout(self, thread: int) -> int:
            return 7

        def VkKeyScanExW(self, character: str, layout: int) -> int:
            return 0x1BF

        def SendInput(self, count: int, events: Any, size: int) -> int:
            assert all(event.ki.wScan == event.ki.wVk + 100 for event in events)
            sent.extend((event.ki.wVk, event.ki.dwFlags) for event in events)
            return count

    keyboard = windows_keyboard.WindowsKeyboardBackend()
    monkeypatch.setattr(windows_keyboard, "user32", FakeUser32())

    keyboard.press(keys)
    assert sent == down
    sent.clear()
    keyboard.release(keys)
    assert sent == [(key, flags | 2) for key, flags in reversed(down)]

    sent.clear()
    keyboard.press(keys)
    sent.clear()
    windows._release_everything()  # The program ends before they are released.
    assert sent == [(key, flags | 2) for key, flags in reversed(down)]


def test_a_key_that_the_layout_lacks_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    from ghostcrawler import windows_keyboard

    class FakeUser32:
        def GetForegroundWindow(self) -> int:
            return 5

        def GetWindowThreadProcessId(self, window: int, process: None) -> int:
            return 6

        def GetKeyboardLayout(self, thread: int) -> int:
            return 7

        def VkKeyScanExW(self, character: str, layout: int) -> int:
            return -1

    keyboard = windows_keyboard.WindowsKeyboardBackend()
    monkeypatch.setattr(windows_keyboard, "user32", FakeUser32())

    result = perform(PressAction(keys="ctrl+~"), FakeMouseBackend(), keyboard=keyboard)

    # Not that it may still be pressed, because it never was.
    assert result.error == "The keyboard layout has no key for ~"
