"""What the parts of the GUI share. Each part knows the others only through what is here.

Everything here is used from the main thread only, as Qt's widgets are.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QWidget

from ghostcrawler.actions import Action, ActionResult
from ghostcrawler.apps import AppsBackend
from ghostcrawler.backend import MouseBackend
from ghostcrawler.geometry import Area, Point
from ghostcrawler.keyboard import KeyboardBackend
from ghostcrawler.screen import Screen, Screenshot, _numbered


class View(Protocol):
    """One section of the GUI. The window makes each once, by calling it with a `Shared`.

    It is kept while another shows, so what was entered stays. Its widget gets a showEvent each
    time it is switched to, which is when to read again what may have changed meanwhile, such as
    the saved settings.
    """

    @property
    def title(self) -> str:
        """Its name in the sidebar."""
        ...

    @property
    def widget(self) -> QWidget:
        """What to show. Always the same one. A View that is a QWidget returns itself."""
        ...

    @property
    def has_unsaved_changes(self) -> bool:
        """Whether closing the GUI now would lose something. Asked only when it is closed."""
        ...


class Busy(Exception):
    """Something else is using the mouse. The message says what, and is shown to the user."""


class Guard(QObject):
    """Lets only one run or Bench go on at a time, and can ask it to stop."""

    changed = Signal()
    """Something began or ended. `refusal` then says whether a Start button should be enabled."""

    def __init__(self) -> None:
        super().__init__()
        self._running: tuple[str, Callable[[], None]] | None = None

    @property
    def refusal(self) -> str | None:
        """Why nothing can begin now, to show to the user. None if something can."""
        return f"Cannot start while {self._running[0]} is going on" if self._running else None

    def begin(self, what: str, stop: Callable[[], None]) -> None:
        """Note that something is going on, until `end`. Raises Busy if something else already is.

        what fits in "while ... is going on", such as "a run" or "the Bench". stop is called to
        ask it to stop. It must return without waiting for that, and may be called again.
        """
        if self.refusal:
            raise Busy(self.refusal)
        self._running = (what, stop)
        self.changed.emit()

    def end(self) -> None:
        """What was going on has ended, however it did. For whoever called `begin` only.

        Only once nothing is left pressed, because a GUI that is waiting to close then does.
        """
        self._running = None
        self.changed.emit()

    def stop(self) -> None:
        """Ask what is going on, if anything, to stop. `changed` says when it has."""
        if self._running:
            _, stop = self._running
            stop()


class WindowControl:
    """Gets the GUI's main window out of the way, and brings it back."""

    def __init__(self, window: QWidget) -> None:
        self.dialog_parent = window
        """The parent for dialogs. To show or hide it, use the methods here."""

    def minimise(self) -> None:
        self.dialog_parent.showMinimized()

    def hide(self) -> None:
        """Take it off the screen and the taskbar. Windows may take a moment to redraw."""
        self.dialog_parent.hide()

    def bring_back(self) -> None:
        """Undo either, to the size it had, and put it in front. Harmless if it is there."""
        self.dialog_parent.setWindowState(self.dialog_parent.windowState() & ~Qt.WindowState.WindowMinimized)
        self.dialog_parent.show()
        self.dialog_parent.raise_()
        self.dialog_parent.activateWindow()


def numbered_monitors(screen: Screen) -> dict[int, Area]:
    """Every monitor by the number that `capture` takes. 1 is the primary one. May raise OSError."""
    return dict(enumerate(_numbered(screen.monitors()), start=1))


@dataclass(frozen=True)
class RunEnd:
    """How a run ended."""

    how: Literal["finished", "failed", "stopped", "cancelled"]
    """Stopped is by a Stop, or because the guard was asked to. Cancelled is the same before
    the first Action: while the Apps are checked, or during the countdown."""
    reason: str = ""
    """For the user, and never with the text of a Type Action. Empty only if it finished."""
    number: int | None = None
    """Which Action it failed or was stopped in, counting from 1. A target that was refused
    before anything started counts as failing in its Action, and a Stop between two Actions as in
    the one that would follow. None if no Action is to blame, such as for damaged settings."""


class Runner(QObject):
    """Runs Actions with the saved settings, with the GUI out of the way.

    After a `run` that did not raise come one `started`, a `result` for each Action that was
    carried out or failed, and one `ended`, whatever happens. By then the window is back and
    the guard is free. Other parts of the GUI may be connected as well.
    """

    started = Signal()
    result = Signal(int, object)
    """The Action's number, counting from 1, and its `ActionResult`. If that is not ok, `ended`
    follows with failed."""
    ended = Signal(object)
    """The `RunEnd`."""

    def run(self, actions: Sequence[Action], countdown_s: float) -> None:
        """Start running actions after a countdown, and return without waiting for the end.

        Raises Busy, and emits nothing, if a run or the Bench is going on. Every other problem,
        such as a target that is on no monitor, comes as an `ended`, maybe before this returns.
        """
        raise NotImplementedError


@dataclass(frozen=True)
class PickedPoint:
    point: Point
    in_window: bool
    """Whether it counts from the window's top-left, and not from the primary monitor's."""


class PointPicker(Protocol):
    """Lets the user pick a point on a screenshot."""

    def pick(self) -> Point | None:
        """The point the user picked, in physical pixels, or None if they cancelled.

        Returns only then, while the GUI stays responsive. If no screenshot can be taken, it
        has told the user why, and gives None.
        """
        ...

    def pick_below(self, above: "ListedAction") -> PickedPoint | None:
        """The same for an Action that is carried out in the window of an Open or Switch.

        Without one such window it tells the user why, and offers a point on the desktop.
        """
        ...


@dataclass(frozen=True, eq=False)
class ListedAction:
    """One Action of the list being edited, which may still have mistakes.

    Never changed, but replaced by another when edited. Each is equal only to itself, so it can
    be a key for what belongs to it, such as its result.
    """

    fields: Mapping[str, object] = field(repr=False)  # It may have a password to type.
    """What has been filled in, by the names the Action format uses, with its type. Blank ones
    are left out. A value with a mistake is kept as it was entered."""
    action: Action | None
    """The Action those fields give, or None while there is a mistake in them."""

    @classmethod
    def of(cls, action: Action) -> "ListedAction":
        filled_in = action.model_dump(exclude_unset=True, exclude_none=True)
        return cls({"type": action.type, **filled_in}, action)


class ActionList(QObject):
    """The list of Actions being edited. The Actions View and the file controls share it."""

    changed = Signal()
    """After any change to `items` or `has_unsaved_changes`, whoever made it."""

    def __init__(self) -> None:
        super().__init__()
        self._items: tuple[ListedAction, ...] = ()
        self._unsaved = False

    @property
    def items(self) -> tuple[ListedAction, ...]:
        return self._items

    @property
    def has_unsaved_changes(self) -> bool:
        return self._unsaved

    @property
    def actions(self) -> list[Action] | None:
        """Every Action in order, to run or save, or None while any of them has a mistake."""
        actions = [item.action for item in self._items if item.action is not None]
        return actions if len(actions) == len(self._items) else None

    def edit(self, items: Iterable[ListedAction]) -> None:
        """Replace the items after an edit by the user, who can now lose unsaved changes.

        Keep using the same object for each item that was not edited. Call this for every edit
        in the form as it is made, so that a save never misses one.
        """
        self._items = tuple(items)
        self._unsaved = True
        self.changed.emit()

    def load(self, actions: Iterable[Action]) -> None:
        """Replace the whole list with one that needs no saving: a file's, or an empty one."""
        self._items = tuple(map(ListedAction.of, actions))
        self._unsaved = False
        self.changed.emit()

    def mark_saved(self) -> None:
        self._unsaved = False
        self.changed.emit()


@dataclass(frozen=True)
class Shared:
    """What every View is given. A View never makes these itself, or imports another View."""

    mouse: MouseBackend
    keyboard: KeyboardBackend
    screen: Screen
    apps: AppsBackend
    runner: Runner
    point_picker: PointPicker
    capture: Callable[[int], Screenshot]
    """`ghostcrawler.capture` for a monitor's number, with the GUI hidden. Raises the same."""
    guard: Guard
    actions: ActionList
    window: WindowControl


class FakeRunner(Runner):
    """A runner that carries out nothing. A test says what happens by calling `end`, and by
    emitting `result`. Like the real one, it uses the guard."""

    def __init__(self, guard: Guard) -> None:
        super().__init__()
        self.runs: list[tuple[list[Action], float]] = []
        """The Actions and the countdown of each run."""
        self.stops_asked = 0
        self._guard = guard

    def run(self, actions: Sequence[Action], countdown_s: float) -> None:
        self._guard.begin("a run", self._stop)
        self.runs.append((list(actions), countdown_s))
        self.started.emit()

    def end(self, end: RunEnd = RunEnd("finished")) -> None:
        self._guard.end()
        self.ended.emit(end)

    def _stop(self) -> None:
        self.stops_asked += 1


class FakePointPicker:
    """A point picker where the user always picks the same point, or cancels if it is None."""

    def __init__(self, point: Point | None = None) -> None:
        self.point = point
        self.times_asked = 0

    def pick(self) -> Point | None:
        self.times_asked += 1
        return self.point

    def pick_below(self, above: ListedAction) -> PickedPoint | None:
        point = self.pick()
        return PickedPoint(point, in_window=True) if point else None
