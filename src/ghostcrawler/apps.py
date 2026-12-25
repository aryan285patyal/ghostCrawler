"""The boundary between GhostCrawler and the Apps on this PC."""

import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class App:
    name: str
    """As the Start menu shows it. Several Apps can have the same one."""
    id: str = field(repr=False)
    """What Windows knows it by, which no other App has. It can be a whole web address, so it is
    never shown."""
    location: str
    """Where it is, to show to the user: a path, a website, or Windows' name for a Store App."""


@dataclass(frozen=True)
class AppWindow:
    """An ordinary window of an App, and not one of its dialogs or menus."""

    id: int
    """Stays the same for as long as the window is open."""
    title: str
    """What it was when Windows was asked."""


class AppsBackend(Protocol):
    """The Apps on a PC and their windows. It makes no decisions, such as which App a name means.

    Any method may raise OSError when the desktop refuses the request.
    """

    def apps(self) -> Sequence[App]:
        """Every App in the Start menu, in no particular order. Windows can take a second."""
        ...

    def open_app(self, app: App) -> None:
        """Ask for it to be started, in a new window if it allows several.

        The window comes later. This can take as long as Windows is busy, or asks the user
        something, and is called in a thread of its own.
        """
        ...

    def is_responding(self, window: AppWindow) -> bool:
        """Whether it takes input now. One that is busy, or has gone, does not."""
        ...

    def windows(self, app: App) -> Sequence[AppWindow]:
        """The App's ordinary windows, also minimised ones, from the front to the back."""
        ...

    def front_window(self) -> AppWindow | None:
        """The ordinary window that is in front, if there is one, whichever App it is of.

        While a dialog or menu is in front, this is the window that it belongs to.
        """
        ...

    def is_showing(self, window: AppWindow) -> bool:
        """Whether it is still there. A minimised one is."""
        ...

    def is_minimised(self, window: AppWindow) -> bool: ...

    def has_more_rights(self, window: AppWindow) -> bool:
        """Whether its App runs as administrator and this program does not. Also if Windows
        will not say, because then it would not let the App be used either."""
        ...

    def restore(self, window: AppWindow) -> None:
        """Ask for a minimised window to be as it was. That takes a moment."""
        ...

    def bring_to_front(self, window: AppWindow) -> None:
        """Ask for it to be in front. It may come slightly later, or not at all."""
        ...


@dataclass(eq=False)
class FakeWindow:
    """A window of a fake PC. A test can change it at any time."""

    app: App
    title: str
    minimised: bool = False
    showing: bool = True
    """False once it is gone."""
    administrator: bool = False
    comes_to_front: bool = True
    """False if Windows says yes, but it never comes."""
    comes_after: int = 0
    """How often it can be asked what is in front before it has come."""
    responds_after: int | None = 0
    """How often it can be asked before it responds. None if it never does."""
    belongs_to: "FakeWindow | None" = None
    """The window that this is a dialog of."""


class FakeAppsBackend:
    """An in-memory PC with the given Apps and windows. The first window is in front."""

    def __init__(self, apps: Sequence[App] = (), windows: Sequence[FakeWindow] = ()) -> None:
        self._apps = apps
        self.opens: FakeWindow | None = None
        """The next window that comes when an App is opened. A plain one if None."""
        self.opens_after: int | None = 0
        """How often an App can be asked for its windows before a new one is there. None if it
        never comes."""
        self.one_window: Sequence[App] = ()
        """The Apps that bring the window they have to the front instead of opening another."""
        self._opening: FakeWindow | None = None
        self.open: list[FakeWindow] = list(windows)
        """From the front to the back. Add one to have it open during a run."""
        self.front: FakeWindow | None = self.open[0] if self.open else None
        """Set it to make another window come to the front."""
        self._coming: FakeWindow | None = None
        self._wait = 0

    def apps(self) -> Sequence[App]:
        return self._apps

    def open_app(self, app: App) -> None:
        for window in self.open:
            if app in self.one_window and window.app == app and window.showing:
                window.minimised = False
                self.front = window
                return
        self._opening = self.opens or FakeWindow(app, app.name)
        self.opens = None

    def is_responding(self, window: AppWindow) -> bool:
        asked = self._at(window)
        if asked.responds_after:
            asked.responds_after -= 1
            return False
        return asked.responds_after == 0 and asked.showing

    def windows(self, app: App) -> Sequence[AppWindow]:
        if self._opening and self._opening.app == app and self.opens_after is not None:
            if self.opens_after:
                self.opens_after -= 1
            else:
                self.open.insert(0, self._opening)
                if self._opening.comes_to_front and not self._opening.comes_after:
                    self.front = self._opening
                self._opening = None
        return [
            self._seen(each)
            for each in self.open
            if each.app == app and each.showing and not each.belongs_to
        ]

    def front_window(self) -> AppWindow | None:
        if self._coming:
            if self._wait:
                self._wait -= 1
            else:
                self.front, self._coming = self._coming, None
        return self._seen(self.front.belongs_to or self.front) if self.front else None

    def is_showing(self, window: AppWindow) -> bool:
        return self._at(window).showing

    def is_minimised(self, window: AppWindow) -> bool:
        return self._at(window).minimised

    def has_more_rights(self, window: AppWindow) -> bool:
        return self._at(window).administrator

    def restore(self, window: AppWindow) -> None:
        self._at(window).minimised = False

    def bring_to_front(self, window: AppWindow) -> None:
        asked = self._at(window)
        if asked.comes_to_front:
            self._coming, self._wait = asked, asked.comes_after

    def _seen(self, window: FakeWindow) -> AppWindow:
        return AppWindow(id(window), window.title)

    def _at(self, window: AppWindow) -> FakeWindow:
        return next(each for each in self.open if id(each) == window.id)


def real_apps() -> AppsBackend:
    """The Apps of the PC this is running on. Raises OSError anywhere but Windows."""
    if sys.platform != "win32":
        raise OSError("Using the real Apps only works on Windows")
    from ghostcrawler.windows_apps import WindowsAppsBackend

    return WindowsAppsBackend()
