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
    """Where it is, to show to the user: a path, a website, or the name of a Store App's package."""


class AppsBackend(Protocol):
    """The Apps on a PC. It makes no decisions, such as which App a name means.

    Any method may raise OSError when the desktop refuses the request.
    """

    def apps(self) -> Sequence[App]:
        """Every App in the Start menu, in no particular order. Windows can take a second."""
        ...


class FakeAppsBackend:
    """An in-memory PC with the given Apps."""

    def __init__(self, apps: Sequence[App] = ()) -> None:
        self._apps = apps

    def apps(self) -> Sequence[App]:
        return self._apps


def real_apps() -> AppsBackend:
    """The Apps of the PC this is running on. Raises OSError anywhere but Windows."""
    if sys.platform != "win32":
        raise OSError("Using the real Apps only works on Windows")
    from ghostcrawler.windows_apps import WindowsAppsBackend

    return WindowsAppsBackend()
