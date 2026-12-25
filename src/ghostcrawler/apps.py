"""The boundary between GhostCrawler and the Apps on this PC."""

import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from ghostcrawler.geometry import Area, Point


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
class Profile:
    """One of the profiles of a browser."""

    name: str
    """As the browser shows it. Several can have the same one."""
    id: str
    """The name of its folder, which no other profile of that browser has."""


@dataclass(frozen=True)
class AppWindow:
    """An ordinary window of an App, and not one of its dialogs or menus."""

    id: int
    """Stays the same for as long as the window is open."""
    title: str
    """What it was when Windows was asked."""


@dataclass(frozen=True)
class AtPoint:
    """What a button would be pressed on at a point."""

    name: str
    """To show to the user, such as "the taskbar", or a window with its title."""
    window: AppWindow | None = None
    """The ordinary window that it is, or that it is a dialog or menu of. None if there is none,
    or if Windows does not say which."""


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

    def profiles(self, app: App) -> Sequence[Profile]:
        """Those that can be chosen, in no particular order. None but for Chrome and Edge."""
        ...

    def open_app_with(self, app: App, profile: Profile | None, value: str | None) -> None:
        """The same as open_app, in one of its profiles, and with a web address or the path of a
        file for it to open.

        The value is passed as one value, or not at all: that raises OSError, as for an App that
        cannot be given one.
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

    def at_point(self, point: Point) -> AtPoint | None:
        """What a button pressed at this point would go to. None if Windows will not say."""
        ...

    def is_showing(self, window: AppWindow) -> bool:
        """Whether it is still there. A minimised one is."""
        ...

    def is_minimised(self, window: AppWindow) -> bool: ...

    def visible_area(self, window: AppWindow) -> Area:
        """Where it is seen on the desktop, in physical pixels, without the invisible border that
        Windows adds. Parts can be off every monitor. Means nothing while it is minimised."""
        ...

    def is_maximised(self, window: AppWindow) -> bool: ...

    def maximise(self, window: AppWindow) -> None:
        """Ask for it to fill its monitor. That takes a moment. If its App does not allow that, it
        stays as it is."""
        ...

    def room(self, window: AppWindow) -> Area:
        """The part of its monitor that the taskbar leaves free. That is the monitor with most of
        it, or the nearest one."""
        ...

    def place(self, window: AppWindow, area: Area) -> None:
        """Ask for it to be seen here. That takes a moment, and its App may choose another size.
        Not for a maximised one."""
        ...

    def has_more_rights(self, window: AppWindow) -> bool:
        """Whether its App runs as administrator and this program does not. Also if Windows
        will not say, because then it would not let the App be used either."""
        ...

    def restore(self, window: AppWindow) -> None:
        """Ask for a minimised or maximised window to be as it was. That takes a moment."""
        ...

    def bring_to_front(self, window: AppWindow) -> None:
        """Ask for it to be in front. It may come slightly later, or not at all."""
        ...

    def is_blocked(self, window: AppWindow) -> bool:
        """Whether it cannot be used until a dialog of its own is answered."""
        ...

    def ask_to_close(self, window: AppWindow) -> None:
        """Ask it to close, as its X button does. That takes a moment, and it may ask something
        and stay."""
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
    closes_after: int = 0
    """How often it can be asked whether it is showing before it has closed."""
    asks_before_closing: bool = False
    """Whether it opens a dialog and stays when it is asked to close."""
    belongs_to: "FakeWindow | None" = None
    """The window that this is a dialog or menu of."""
    area: Area = Area(0, 0, 1920, 1080)
    """Where it is seen. Change it to move the window."""
    maximised: bool = False
    can_maximise: bool = True
    smallest: tuple[int, int] = (1, 1)
    """The least width and height that its App allows."""
    sized_after: int = 0
    """How often it can be asked for its size before it has a new one."""
    on_top: bool = False
    """Whether it is above the others even when it is not in front, as the taskbar is."""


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
        self.browser_profiles: Mapping[App, Sequence[Profile]] = {}
        self.takes_nothing: Sequence[App] = ()
        """The Apps that cannot be given anything to open."""
        self.opened_with: list[tuple[App, Profile | None, str | None]] = []
        """What Apps were given, exactly as it was."""
        self._opening: FakeWindow | None = None
        self.open: list[FakeWindow] = list(windows)
        """From the front to the back. Add one to have it open during a run."""
        self.front: FakeWindow | None = self.open[0] if self.open else None
        """Set it to make another window come to the front."""
        self._coming: FakeWindow | None = None
        self._wait = 0
        self._closing: dict[FakeWindow, int] = {}
        self._before_maximised: dict[FakeWindow, Area] = {}
        self._sizing: dict[FakeWindow, tuple[int, Area]] = {}
        self.monitor_room: Area = Area(-1920, 0, 1920, 1040)
        """What the taskbar leaves free for every window."""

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

    def profiles(self, app: App) -> Sequence[Profile]:
        return self.browser_profiles.get(app, ())

    def open_app_with(self, app: App, profile: Profile | None, value: str | None) -> None:
        if app in self.takes_nothing:
            raise OSError("It cannot be given anything to open")
        self.opened_with.append((app, profile, value))
        self.open_app(app)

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

    def at_point(self, point: Point) -> AtPoint | None:
        for each in sorted(self.open, key=self._depth):
            if each.showing and not each.minimised and point in each.area:
                return AtPoint(f'the window "{each.title}"', self._seen(each.belongs_to or each))
        return AtPoint("the desktop")

    def _depth(self, window: FakeWindow) -> int:
        """Lower for what is above. Its own dialogs are above the window in front."""
        if window.on_top:
            return 0
        if self.front and window.belongs_to is self.front:
            return 1
        return 2 if window is self.front else 3

    def is_showing(self, window: AppWindow) -> bool:
        asked = self._at(window)
        if asked in self._closing:
            if self._closing[asked]:
                self._closing[asked] -= 1
            else:
                del self._closing[asked]
                asked.showing = False
                self.front = next((each for each in self.open if each.showing), None)
        return asked.showing

    def is_minimised(self, window: AppWindow) -> bool:
        return self._at(window).minimised

    def visible_area(self, window: AppWindow) -> Area:
        asked = self._at(window)
        if asked in self._sizing:
            left, area = self._sizing.pop(asked)
            if left:
                self._sizing[asked] = left - 1, area
            else:
                asked.area = area
        return asked.area

    def is_maximised(self, window: AppWindow) -> bool:
        return self._at(window).maximised

    def maximise(self, window: AppWindow) -> None:
        asked = self._at(window)
        if asked.can_maximise and not asked.maximised:
            self._before_maximised[asked] = asked.area
            asked.maximised, asked.area = True, Area(0, 0, 1920, 1040)

    def room(self, window: AppWindow) -> Area:
        return self.monitor_room

    def place(self, window: AppWindow, area: Area) -> None:
        asked = self._at(window)
        assert not asked.maximised, "Windows would then take it for maximised at any size"
        width, height = max(area.width, asked.smallest[0]), max(area.height, asked.smallest[1])
        area = Area(area.left, area.top, area.left + width, area.top + height)
        self._sizing[asked] = asked.sized_after, area

    def has_more_rights(self, window: AppWindow) -> bool:
        return self._at(window).administrator

    def restore(self, window: AppWindow) -> None:
        asked = self._at(window)
        if asked.minimised:
            asked.minimised = False  # It can still be maximised.
        elif asked.maximised:
            asked.maximised = False
            asked.area = self._before_maximised.pop(asked, asked.area)

    def bring_to_front(self, window: AppWindow) -> None:
        asked = self._at(window)
        if asked.comes_to_front:
            self._coming, self._wait = asked, asked.comes_after

    def is_blocked(self, window: AppWindow) -> bool:
        asked = self._at(window)
        return any(each.showing and each.belongs_to is asked for each in self.open)

    def ask_to_close(self, window: AppWindow) -> None:
        asked = self._at(window)
        if asked.asks_before_closing:
            self.front = FakeWindow(asked.app, "Save changes?", belongs_to=asked)
            self.open.insert(0, self.front)
        else:
            self._closing[asked] = asked.closes_after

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
