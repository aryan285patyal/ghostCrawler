"""The Apps and browser profiles on this PC, for choosing them and finding wrong names."""

from collections.abc import Mapping, Sequence
from threading import Thread
from time import monotonic

from PySide6.QtCore import QObject, QTimer, Signal

from ghostcrawler.action_error import ActionError
from ghostcrawler.app_names import AppNameError, find_app, list_apps
from ghostcrawler.apps import App, AppsBackend, Profile
from ghostcrawler.browser_profiles import find_profile

LOOK_EVERY_MS = 20
OLD_AFTER_S = 30
"""When to list the Apps again if they are needed, because one may have been installed."""


class AppsOnPC(QObject):
    """Never waits for Windows: it has what was read last, and says when there is more."""

    changed = Signal()

    def __init__(self, backend: AppsBackend | None = None) -> None:
        """Without a backend it knows nothing, and so finds no mistakes."""
        super().__init__()
        self.apps: Sequence[App] | None = None
        """In alphabetical order. None if they have not been read."""
        self.problem = ""
        """Why Windows did not list the Apps, if it did not, to show to the user."""
        self._backend = backend
        self._called: dict[str, App | str] = {}
        """What was found for each name so far: the App, or what is wrong with the name. Finding
        similar names takes a few milliseconds, and a list can have many."""
        self._read_at = -float("inf")
        self._profiles: dict[App, Sequence[Profile] | OSError] = {}
        self._wanted: set[App] = set()
        """The Apps whose profiles are still to be read."""
        self._reading: _Reading | None = None
        self._timer = QTimer(self, interval=LOOK_EVERY_MS)
        self._timer.timeout.connect(self._look)

    @property
    def is_reading_apps(self) -> bool:
        return self.apps is None and self._reading is not None

    def read(self) -> None:
        """Read everything in the background, unless that was done a moment ago."""
        if self._backend and not self._reading and monotonic() - self._read_at > OLD_AFTER_S:
            self._start(_Reading(self._backend, list(self._profiles), apps_too=True))

    def find(self, name: object) -> App | None:
        """The one App with this name or location, if it is known."""
        found = self._look_up(str(name))
        return found if isinstance(found, App) else None

    def profiles(self, app: App) -> Sequence[Profile]:
        """Those of a browser. None at first, while they are being read. Raises OSError if they
        cannot be."""
        known = self._profiles.get(app)
        if known is None:
            self._wanted.add(app)
            self._read_wanted()
            return ()
        if isinstance(known, OSError):
            raise OSError(str(known))  # Another, as each time one is raised it grows.
        return known

    def mistakes(self, fields: Mapping[str, object]) -> list[tuple[str, str]]:
        """The fields of an Action whose names mean nothing on this PC, each with what is wrong."""
        if not fields.get("app") or self.apps is None:
            return []
        app = self._look_up(str(fields["app"]))
        if isinstance(app, str):
            return [("app", app)]
        if fields.get("profile"):
            try:
                self.profiles(app)
                if app in self._profiles:
                    find_profile(str(fields["profile"]), app, self)
            except (ActionError, OSError) as problem:
                return [("profile", str(problem))]
        return []

    def _look_up(self, name: str) -> App | str:
        if name not in self._called:
            try:
                self._called[name] = find_app(name, self.apps or ())
            except AppNameError as problem:
                self._called[name] = str(problem)
        return self._called[name]

    def _read_wanted(self) -> None:
        if self._backend and self._wanted and not self._reading:
            self._start(_Reading(self._backend, list(self._wanted), apps_too=False))

    def _start(self, reading: "_Reading") -> None:
        self._reading = reading
        self._timer.start()

    def _look(self) -> None:
        reading = self._reading
        assert reading
        if reading.is_going_on:
            return
        self._timer.stop()
        self._reading = None
        if reading.apps_too:
            self.problem = reading.problem
            if reading.apps is not None:
                self.apps, self._read_at = reading.apps, monotonic()
                self._called.clear()
        self._profiles.update(reading.profiles)
        self._wanted -= reading.profiles.keys()
        self._read_wanted()
        self.changed.emit()


class _Reading:
    """In a thread of its own, because Windows can take a second or more to list its Apps.

    When the GUI closes it is left to finish alone. It knows nothing of Qt, whose objects must
    not be destroyed there.
    """

    def __init__(self, backend: AppsBackend, profiles_of: Sequence[App], apps_too: bool) -> None:
        self.apps: Sequence[App] | None = None
        self.problem = ""
        self.profiles: dict[App, Sequence[Profile] | OSError] = {}
        self.apps_too = apps_too
        self._profiles_of = profiles_of
        self._backend = backend
        self._thread = Thread(target=self._read, name="read the Apps", daemon=True)
        self._thread.start()

    @property
    def is_going_on(self) -> bool:
        return self._thread.is_alive()

    def _read(self) -> None:
        if self.apps_too:
            try:
                self.apps = list_apps(apps=self._backend)
            except Exception as failure:
                self.problem = f"The Apps on this PC could not be listed: {_words(failure)}"
        for app in self._profiles_of:
            try:
                self.profiles[app] = self._backend.profiles(app)
            except Exception as failure:
                self.profiles[app] = OSError(f"The profiles could not be read: {_words(failure)}")


def _words(failure: Exception) -> str:
    # Only those of an OSError are meant for the user.
    return str(failure) if isinstance(failure, OSError) and str(failure) else type(failure).__name__
