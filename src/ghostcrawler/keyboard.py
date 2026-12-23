"""The boundary between GhostCrawler and the real keyboard."""

import sys
from typing import NamedTuple, Protocol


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

    def press(self, keys: tuple[str, ...]) -> None:
        """Push keys down in order. Windows keeps them down until they are released."""
        ...

    def release(self, keys: tuple[str, ...]) -> None:
        """Let go of keys in reverse order, if they were pressed with this keyboard."""
        ...

    def front_window(self) -> Window | None:
        """The window that typing goes to now, if there is one."""
        ...


class FakeKeyboardBackend:
    """An in-memory keyboard that records what is typed with it."""

    def __init__(self, window: Window | None = Window(1, "Notes")) -> None:
        self.typed: list[str] = []
        self.pressed: list[tuple[str, tuple[str, ...]]] = []
        """Every press and release, with its keys."""
        self.window = window

    def type_character(self, character: str) -> None:
        self.typed.append(character)

    def press(self, keys: tuple[str, ...]) -> None:
        self.pressed.append(("press", keys))

    def release(self, keys: tuple[str, ...]) -> None:
        self.pressed.append(("release", keys))

    def front_window(self) -> Window | None:
        return self.window


def real_keyboard() -> KeyboardBackend:
    """The keyboard of the PC this is running on. Raises OSError anywhere but Windows."""
    if sys.platform != "win32":
        raise OSError("Controlling the real keyboard only works on Windows")
    from ghostcrawler.windows_keyboard import WindowsKeyboardBackend

    return WindowsKeyboardBackend()
