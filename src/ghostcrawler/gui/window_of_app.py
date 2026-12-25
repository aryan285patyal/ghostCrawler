"""Finding the window that a point is measured from, while a list of Actions is being built."""

from collections.abc import Sequence
from threading import Thread

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout, QWidget

from ghostcrawler.action_error import ActionError
from ghostcrawler.action_order import GIVES_A_WINDOW
from ghostcrawler.actions import OpenAction, SwitchAction
from ghostcrawler.apps import AppsBackend, AppWindow
from ghostcrawler.geometry import Area
from ghostcrawler.gui.shared import ListedAction
from ghostcrawler.switching import find_window
from ghostcrawler.working_window import WorkingWindow

LOOK_EVERY_MS = 20


def gives_window_to(item: ListedAction, items: Sequence[ListedAction]) -> ListedAction | None:
    """The Open or Switch whose window an Action of the list is carried out in, if there is one."""
    for each in reversed(items[: items.index(item)]):
        if each.fields["type"] == "close":
            return None
        if each.fields["type"] in GIVES_A_WINDOW:
            return each
    return None


class MeasuredWindow:
    """A window that is open now, to measure a point from."""

    def __init__(self, window: AppWindow, apps: AppsBackend) -> None:
        self.title = window.title
        self._window = window
        self._apps = apps

    def area(self) -> Area:
        """Where it is seen now. Raises ActionError if it is not on the desktop."""
        try:
            if not self._apps.is_showing(self._window):
                raise ActionError(f'The window "{self.title}" is not there any more')
            if self._apps.is_minimised(self._window):
                raise ActionError(f'The window "{self.title}" is minimised. Restore it first')
            return self._apps.visible_area(self._window)
        except OSError as failure:
            raise ActionError(
                f'Windows does not say where the window "{self.title}" is: {failure}'
            ) from failure


def look_for_window(
    above: ListedAction, apps: AppsBackend, parent: QWidget
) -> MeasuredWindow | None:
    """The window that an Open or Switch means, or None if the user cancelled.

    The GUI stays responsive meanwhile. Raises ActionError, for the user, if there is not
    exactly one, or it is minimised.
    """
    action = above.action
    if not isinstance(action, OpenAction | SwitchAction):
        name = str(above.fields["type"]).capitalize()
        raise ActionError(f"The {name} above has a mistake. Correct it first")
    search = _Search(action, apps)
    dialog = _SearchDialog(search, action.app, parent)
    try:
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
    finally:
        dialog.deleteLater()
    if search.failure:
        raise search.failure
    return search.found


class _Search:
    """In a thread of its own, because Windows can take a second or more to list its Apps.

    After a cancel it is left to finish alone. It knows nothing of Qt, whose objects must not be
    destroyed there.
    """

    def __init__(self, action: OpenAction | SwitchAction, apps: AppsBackend) -> None:
        self.found: MeasuredWindow | None = None
        self.failure: Exception | None = None
        self._action = action
        self._apps = apps
        self._thread = Thread(target=self._look, name="look for a window", daemon=True)
        self._thread.start()

    @property
    def is_going_on(self) -> bool:
        return self._thread.is_alive()

    def _look(self) -> None:
        try:
            found = MeasuredWindow(self._the_window(), self._apps)
            found.area()  # So that it is known now if it has none.
            self.found = found
        except OSError as failure:
            self.failure = ActionError(f"Windows could not be asked for it: {failure}")
        except Exception as failure:
            self.failure = failure

    def _the_window(self) -> AppWindow:
        app = WorkingWindow(self._apps).find_app(self._action.app)
        if isinstance(self._action, SwitchAction):
            return find_window(app, self._action.title, self._apps)
        windows = self._apps.windows(app)
        if not windows:
            raise ActionError(f"{app.name} has no window. Open it first")
        if len(windows) > 1:
            titles = (window.title or "(no title)" for window in windows)
            raise ActionError(
                "\n".join([f"{app.name} has several windows. Leave only one open:", *titles])
            )
        return windows[0]


class _SearchDialog(QDialog):
    """Keeps the list from being changed or run meanwhile. Accepted once the search is over."""

    def __init__(self, search: _Search, app: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._search = search
        self.setWindowTitle("Pick a point")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        words = QLabel()
        words.setTextFormat(Qt.TextFormat.PlainText)
        words.setText(f"Looking for the window of {app}...")
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(words)
        layout.addWidget(cancel, alignment=Qt.AlignmentFlag.AlignRight)
        self._timer = QTimer(self, interval=LOOK_EVERY_MS)
        self._timer.timeout.connect(self._look)
        self._timer.start()

    def _look(self) -> None:
        if not self._search.is_going_on:
            self._timer.stop()
            self.accept()
