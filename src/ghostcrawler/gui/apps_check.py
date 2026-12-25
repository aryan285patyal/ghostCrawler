"""Checking the Apps in a list before it is run, without freezing the GUI."""

from collections.abc import Callable, Sequence
from threading import Thread

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout, QWidget

from ghostcrawler.actions import Action, OpenAction, SwitchAction
from ghostcrawler.apps import AppsBackend
from ghostcrawler.backend import StopCheck
from ghostcrawler.list_check import check_list
from ghostcrawler.working_window import WorkingWindow

LOOK_EVERY_MS = 20


class AppsCheck(QObject):
    """Checks a list as `check_list` does, with a dialog that keeps it from being changed."""

    ended = Signal(object)
    """Comes once for each `start`, with the dialog gone again. It has the exception that ended
    the check, or None if the list has no mistake. For a list without Apps, which takes no time,
    it comes before `start` returns."""

    def __init__(self, apps: AppsBackend) -> None:
        super().__init__()
        self._apps = apps
        self._work: _Work | None = None
        self._dialog: QDialog | None = None
        self._check: StopCheck = lambda: None
        self._timer = QTimer(self, interval=LOOK_EVERY_MS)
        self._timer.timeout.connect(self._look)

    def start(
        self, actions: Sequence[Action], check: StopCheck, stop: Callable[[], None], parent: QWidget
    ) -> None:
        """Call check often. Whatever it raises ends this at once. stop is called if the user
        cancels, and has to make check raise."""
        self._check = check
        if not any(isinstance(action, OpenAction | SwitchAction) for action in actions):
            self.ended.emit(_mistake(actions, self._apps))
            return
        self._work = _Work(actions, self._apps)
        self._dialog = _dialog(stop, parent)
        self._dialog.show()
        self._timer.start()

    def _look(self) -> None:
        assert self._work and self._dialog
        try:
            self._check()  # First, so that nothing goes on after a Stop.
            if self._work.is_going_on:
                return
            why = self._work.mistake
        except Exception as problem:
            why = problem
        self._timer.stop()
        self._work = None
        self._dialog.hide()
        self._dialog.deleteLater()
        self._dialog = None
        self.ended.emit(why)


class _Work:
    """In a thread of its own, because Windows can take a second or more to list its Apps.

    After a Stop it is left to finish alone. It only looks, and knows nothing of Qt, whose
    objects must not be destroyed there.
    """

    def __init__(self, actions: Sequence[Action], apps: AppsBackend) -> None:
        self.mistake: Exception | None = None
        self._actions = actions
        self._apps = apps
        self._thread = Thread(target=self._look, name="check the Apps", daemon=True)
        self._thread.start()

    @property
    def is_going_on(self) -> bool:
        return self._thread.is_alive()

    def _look(self) -> None:
        self.mistake = _mistake(self._actions, self._apps)


def _mistake(actions: Sequence[Action], apps: AppsBackend) -> Exception | None:
    try:
        check_list(actions, WorkingWindow(apps))
    except Exception as problem:
        return problem
    return None


def _dialog(stop: Callable[[], None], parent: QWidget) -> QDialog:
    dialog = QDialog(parent)
    dialog.setWindowTitle("Run")
    dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    cancel = QPushButton("Cancel")
    cancel.clicked.connect(dialog.reject)
    dialog.rejected.connect(stop)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Checking the Apps in the list..."))
    layout.addWidget(cancel, alignment=Qt.AlignmentFlag.AlignRight)
    return dialog
