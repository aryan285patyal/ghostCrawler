"""The controls of the form for what only Open and Switch have: an App, a profile and a size."""

from collections import Counter
from collections.abc import Callable, Sequence

from PySide6.QtCore import QDir, QEvent, QModelIndex, QObject, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QFocusEvent, QKeyEvent, QStandardItem, QStandardItemModel, QWheelEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QCompleter,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QToolButton,
    QWidget,
)

from ghostcrawler.gui.apps_on_pc import AppsOnPC

BROWSERS = ("google chrome", "microsoft edge")
"""The Apps that have profiles to choose, also when they are not on this PC."""
SHOWN_AT_ONCE = 12
TO_ENTER = Qt.ItemDataRole.UserRole
"""Has what a name in a list stands for, which differs if several have that name."""
AS_IT_IS, MAXIMISED, GIVEN = range(3)
"""The places in the list of sizes."""


class SearchLine(QLineEdit):
    """A line to type a name in, with a list of known ones that gets shorter meanwhile.

    Any name can be entered, because the list of Actions may be for another PC.
    """

    entered = Signal(object)
    """What it has now, or None if it is blank."""
    list_wanted = Signal()
    """The user wants to see the list. It may be old, or not be there yet."""

    def __init__(self) -> None:
        super().__init__()
        self.setClearButtonEnabled(True)
        self._names = QStandardItemModel(self)
        self._entries: list[tuple[str, str]] = []
        self._waiting = False
        """Whether the user wants to see a list that is not there yet."""
        self._all = False
        """Whether the user asked for the list, and did not only type."""
        self._popup_made: QAbstractItemView | None = None
        # Not with setCompleter, which would enter each name that the arrow keys pass.
        self._completer = QCompleter(self._names, self)
        self._completer.setWidget(self)
        self._completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setMaxVisibleItems(SHOWN_AT_ONCE)
        self._completer.activated[QModelIndex].connect(  # type: ignore[index]
            lambda index: self.setText(index.data(TO_ENTER))
        )
        self.textEdited.connect(lambda: self._search())
        self.textChanged.connect(lambda text: self.entered.emit(text or None))
        self.button = QToolButton()
        """Opens the list. The Down key does the same."""
        self.button.setArrowType(Qt.ArrowType.DownArrow)
        self.button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.button.clicked.connect(self._show_all)

    def fill(self, value: object) -> None:
        self.setText(str(value))

    def setAccessibleName(self, name: str) -> None:
        super().setAccessibleName(name)
        self.button.setAccessibleName(f"List for {name}")
        self.button.setToolTip("Show the list. The Down key does the same")

    def offer(self, names: Sequence[tuple[str, str]]) -> None:
        """The known names, in order, each with what tells it from others with the same name.

        That is what is entered if there are others.
        """
        count = Counter(name.casefold() for name, _ in names)
        entries = [
            (name, name) if count[name.casefold()] == 1 else (f"{name} ({other})", other)
            for name, other in names
        ]
        if entries == self._entries:
            return
        self._entries = entries
        was_open = self._popup.isVisible() if self._names.rowCount() else False
        self._names.clear()
        for shown, entry in entries:
            item = QStandardItem(shown)
            item.setData(entry, TO_ENTER)
            self._names.appendRow(item)
        if (was_open or self._waiting) and self.hasFocus():
            self._show_names()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Down:
            self._show_all()
        else:
            super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        if event.reason() != Qt.FocusReason.PopupFocusReason:
            self._waiting = False
        super().focusOutEvent(event)

    @property
    def _popup(self) -> QAbstractItemView:
        """Made only once it is needed, because it is a window of its own."""
        if self._popup_made is None:
            self._popup_made = self._completer.popup()
            assert self._popup_made
            self._popup_made.installEventFilter(self)
        return self._popup_made

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Tab enters the name that the arrow keys came to, as Enter does, and goes on."""
        if isinstance(event, QKeyEvent) and event.type() == QEvent.Type.KeyPress:
            chosen = self._popup.currentIndex()
            if event.key() == Qt.Key.Key_Tab and chosen.isValid():
                name = chosen.data(TO_ENTER)
                self._popup.hide()
                self.setText(name)
                QApplication.sendEvent(self, event)
                return True
        return super().eventFilter(watched, event)

    def _show_all(self) -> None:
        self.setFocus()
        self.list_wanted.emit()
        self._all = True
        self._show_names()

    def _search(self) -> None:
        self._all = False
        self._show_names()

    def _show_names(self) -> None:
        """Those with the text in them. All if the user asked for the list, and the text is a
        whole name or in none of them."""
        self._waiting = not self._entries
        if self._waiting:
            return
        popup, text = self._popup, self.text()
        self._completer.setCompletionPrefix(text)
        entered = [entry.casefold() for _, entry in self._entries]
        same = entered.index(text.casefold()) if text.casefold() in entered else None
        if self._all and (same is not None or not self._completer.completionCount()):
            self._completer.setCompletionPrefix("")
            self._completer.complete()
            if same is not None:
                popup.setCurrentIndex(self._completer.completionModel().index(same, 0))
        elif same is not None and self._completer.completionCount() == 1:
            popup.hide()  # There is nothing left to choose.
        else:
            self._completer.complete()


class SizeControl(QWidget):
    """The size of a window: as it is, maximised, or a width and height."""

    entered = Signal(object)

    def __init__(self, read: Callable[[str], object]) -> None:
        """read gives the number in a text, or None for a blank one."""
        super().__init__()
        self._read = read
        self._how = _Sizes()
        self._how.addItems(["as it is", "maximised", "width and height"])
        self._how.activated.connect(lambda: self._changed(chosen=True))
        self.setFocusProxy(self._how)
        self._sides = {"width": QLineEdit(), "height": QLineEdit()}
        self._given = QWidget()
        given = QHBoxLayout(self._given)
        given.setContentsMargins(0, 0, 0, 0)
        for name, side in self._sides.items():
            side.setAccessibleName(name.capitalize())
            side.textChanged.connect(lambda: self._changed())
            label = QLabel(name.capitalize())
            label.setBuddy(side)
            given.addWidget(label)
            given.addWidget(side)
        given.addWidget(QLabel("px"))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._how)
        layout.addWidget(self._given, 1)
        layout.addStretch()
        self._given.hide()

    def fill(self, value: object) -> None:
        if isinstance(value, dict):
            how = GIVEN
            for name, side in self._sides.items():
                with QSignalBlocker(side):
                    side.setText(str(value.get(name, "")))
        else:
            how = MAXIMISED if value == "maximised" else AS_IT_IS
        self._how.setCurrentIndex(how)
        self._given.setVisible(how == GIVEN)

    def setPlaceholderText(self, text: str) -> None:
        """Nothing to do, as it always says what it is."""

    # The list is what a screen reader comes to, and not this whole.

    def setAccessibleName(self, name: str) -> None:
        self._how.setAccessibleName(name)

    def setAccessibleDescription(self, description: str) -> None:
        for each in (self._how, *self._sides.values()):
            each.setAccessibleDescription(description)

    def _changed(self, chosen: bool = False) -> None:
        how = self._how.currentIndex()
        self._given.setVisible(how == GIVEN)
        if how == GIVEN:
            sides = {name: self._read(side.text()) for name, side in self._sides.items()}
            self.entered.emit({name: side for name, side in sides.items() if side is not None})
        elif chosen:
            self.entered.emit("maximised" if how == MAXIMISED else None)


class _Sizes(QComboBox):
    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()  # Scrolling the form must not change what the pointer happens to be over.


def size_in_words(value: object) -> str:
    """For the one line that sums up an Action, also if the size is not finished."""
    if isinstance(value, dict):
        return f"{value.get('width', '?')}x{value.get('height', '?')}"
    return str(value)


def offer_apps(line: SearchLine, apps: AppsOnPC) -> None:
    line.offer([(app.name, app.location) for app in apps.apps or ()])
    line.setPlaceholderText(
        "Reading the list of Apps..." if apps.is_reading_apps else "Type to search"
    )


def offer_profiles(line: SearchLine, app_name: object, apps: AppsOnPC) -> bool:
    """Offer those of the App with this name, and say whether to show the line at all.

    One that is filled in always shows, so that it is never kept or lost without the user
    seeing it.
    """
    app = apps.find(app_name) if app_name else None
    known: Sequence[tuple[str, str]] = []
    problem = ""
    try:
        if app:
            known = sorted(
                ((each.name, each.id) for each in apps.profiles(app)),
                key=lambda each: (each[0].casefold(), each[1]),
            )
    except OSError as failure:
        problem = str(failure)
    line.offer(known)
    line.setPlaceholderText(problem or "Not set")
    is_browser = app.name if app else str(app_name)
    return bool(line.text() or known or line.hasFocus() or is_browser.casefold() in BROWSERS)


def choose_file(parent: QWidget) -> str | None:
    """The full path of a file, by Windows' own dialog, or None if the user cancelled."""
    dialog = QFileDialog(parent, "Choose a file to open in the App")
    dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
    chosen = dialog.exec() == QDialog.DialogCode.Accepted
    path = QDir.toNativeSeparators(dialog.selectedFiles()[0]) if chosen else None
    dialog.deleteLater()
    return path
