"""The boundary between GhostCrawler and the real keyboard."""

import sys
from typing import Literal, NamedTuple, Protocol, runtime_checkable


class Window(NamedTuple):
    id: int
    """Stays the same for as long as the window is open."""
    title: str


class KeyboardBackend(Protocol):
    """A keyboard, and the window that receives what is typed.

    Any method may raise OSError when the desktop refuses the request.
    """

    def type_character(self, character: str) -> None:
        """Type one character. A new line presses Enter and a tab presses Tab."""
        ...

    def front_window(self) -> Window | None:
        """The window that typing goes to now, if there is one."""
        ...


@runtime_checkable
class ShortcutKeyboard(KeyboardBackend, Protocol):
    """Optional keyboard backend capability for Press Actions."""

    def press_chord(self, keys: tuple[str, ...]) -> None:
        """Press all the named keys in order and release them in reverse."""
        ...


class FakeKeyboardBackend:
    """An in-memory keyboard that records what is typed with it."""

    def __init__(self, window: Window | None = Window(1, "Notes")) -> None:
        self.typed: list[str] = []
        self.key_events: list[tuple[Literal["down", "up"], str]] = []
        self.window = window

    def type_character(self, character: str) -> None:
        self.typed.append(character)

    def front_window(self) -> Window | None:
        return self.window

    def press_chord(self, keys: tuple[str, ...]) -> None:
        if keys == ("backspace",) and self.typed:
            self.typed.pop()
        self.key_events.extend(("down", key) for key in keys)
        self.key_events.extend(("up", key) for key in reversed(keys))


def real_keyboard() -> ShortcutKeyboard:
    """The keyboard of the PC this is running on. Raises OSError anywhere but Windows."""
    if sys.platform != "win32":
        raise OSError("Controlling the real keyboard only works on Windows")
    from ghostcrawler.windows_keyboard import WindowsKeyboardBackend

    return WindowsKeyboardBackend()
