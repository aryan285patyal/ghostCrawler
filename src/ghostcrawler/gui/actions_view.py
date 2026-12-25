"""The View for building a list of Actions and running them."""

from collections.abc import Callable, Sequence

from PySide6.QtCore import QModelIndex, QSignalBlocker, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStyle,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ghostcrawler.actions import ActionResult
from ghostcrawler.gui.action_files import ActionFiles
from ghostcrawler.gui.action_form import ActionForm, kinds_of_action, new_action, summary
from ghostcrawler.gui.apps_on_pc import AppsOnPC
from ghostcrawler.gui.shared import Busy, ListedAction, RunEnd, Shared
from ghostcrawler.gui.window_of_app import gives_window_to

COUNTDOWN_S = 3
LONGEST_COUNTDOWN_S = 600
SUMMARY_WIDTH = 260
NUMBER, SUMMARY, RESULT = range(3)
NOT_REACHED = "Not reached"

DONE = QStyle.StandardPixmap.SP_DialogApplyButton
FAILED = QStyle.StandardPixmap.SP_MessageBoxCritical
STOPPED = QStyle.StandardPixmap.SP_MediaStop
MISTAKE = QStyle.StandardPixmap.SP_MessageBoxWarning

_Result = tuple[str, QStyle.StandardPixmap | None]
"""What to show beside an Action."""


class ActionsView(QWidget):
    title = "Actions"

    def __init__(self, shared: Shared) -> None:
        super().__init__()
        self._actions = shared.actions
        self._runner = shared.runner
        self._guard = shared.guard
        self._selected: ListedAction | None = None
        self._results: dict[ListedAction, _Result] = {}
        """Of the last run. An Action that is edited is another object, and so has none."""
        self._running: Sequence[ListedAction] = ()
        """What this View asked to run, in order, until that run has ended."""
        self._pressed: QPushButton | None = None
        self._last_end = ""
        self._listed = self._actions.items
        """The items when the list last changed."""

        self._apps = AppsOnPC(shared.apps)
        self._form = ActionForm(
            shared.point_picker,
            lambda: gives_window_to(self._selected, self._actions.items) if self._selected else None,
            self._apps,
        )
        self._form.edited.connect(self._replace_selected)
        content = QSplitter()
        content.setChildrenCollapsible(False)
        content.addWidget(self._make_list())
        content.addWidget(self._form)
        content.setSizes([500, 400])
        layout = QVBoxLayout(self)
        layout.addWidget(ActionFiles(shared.actions))
        layout.addWidget(content, 1)
        layout.addLayout(self._make_run_controls())
        self._status = QLabel()
        self._status.setTextFormat(Qt.TextFormat.PlainText)
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        self._actions.changed.connect(self._list_changed)
        self._apps.changed.connect(self._show_list)
        self._guard.changed.connect(self._show_what_can_be_done)
        self._runner.started.connect(self._started)
        self._runner.result.connect(self._finished_one)
        self._runner.ended.connect(self._ended)
        self._show_list()

    @property
    def widget(self) -> QWidget:
        return self

    @property
    def has_unsaved_changes(self) -> bool:
        return self._actions.has_unsaved_changes

    def _make_list(self) -> QWidget:
        self._tree = QTreeWidget()
        self._tree.setAccessibleName("List of Actions")
        self._tree.setHeaderLabels(["#", "Action", "Result"])
        self._tree.setRootIsDecorated(False)
        self._tree.setUniformRowHeights(True)
        # So that a long reason can be scrolled to, and is not cut off.
        self._tree.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        header = self._tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(NUMBER, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(RESULT, QHeaderView.ResizeMode.ResizeToContents)
        header.resizeSection(SUMMARY, SUMMARY_WIDTH)
        self._tree.itemSelectionChanged.connect(self._selection_changed)

        add = QPushButton("Add")
        menu = QMenu(add)
        for kind, name in kinds_of_action().items():
            menu.addAction(name).triggered.connect(lambda _, kind=kind: self._add(kind))
        add.setMenu(menu)
        self._duplicate_button = _button("Duplicate", self._duplicate)
        self._remove_button = _button("Remove", self._remove)
        self._up_button = _button("Move up", lambda: self._move(-1))
        self._down_button = _button("Move down", lambda: self._move(1))
        for keys, button in (
            ("Delete", self._remove_button),
            ("Alt+Up", self._up_button),
            ("Alt+Down", self._down_button),
        ):
            shortcut = QShortcut(QKeySequence(keys), self._tree)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(button.click)  # Which does nothing while it is disabled.
            button.setToolTip(f"{keys} in the list")
        buttons = QHBoxLayout()
        for each in (
            add,
            self._duplicate_button,
            self._remove_button,
            self._up_button,
            self._down_button,
        ):
            buttons.addWidget(each)
        buttons.addStretch()
        whole = QWidget()
        layout = QVBoxLayout(whole)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._tree)
        layout.addLayout(buttons)
        return whole

    def _make_run_controls(self) -> QHBoxLayout:
        self._run_selected_button = _button("Run selected", self._run_selected)
        self._run_all_button = _button("Run all", self._run_all)
        self._countdown = QSpinBox()
        self._countdown.setAccessibleName("Countdown")
        self._countdown.setRange(0, LONGEST_COUNTDOWN_S)
        self._countdown.setSuffix(" s")
        self._countdown.setValue(COUNTDOWN_S)
        label = QLabel("Countdown")
        label.setBuddy(self._countdown)
        row = QHBoxLayout()
        row.addWidget(self._run_selected_button)
        row.addWidget(self._run_all_button)
        row.addWidget(label)
        row.addWidget(self._countdown)
        row.addStretch()
        return row

    # Editing the list

    def _add(self, kind: str) -> None:
        self._insert_after_selected(new_action(kind))
        self._form.focus_first()

    def _duplicate(self) -> None:
        assert self._selected
        # Another object, so that it gets results of its own.
        self._insert_after_selected(ListedAction(self._selected.fields, self._selected.action))

    def _insert_after_selected(self, new: ListedAction) -> None:
        items = list(self._actions.items)
        where = items.index(self._selected) + 1 if self._selected else len(items)
        items.insert(where, new)
        self._edit(items, new)

    def _remove(self) -> None:
        assert self._selected
        items = list(self._actions.items)
        where = items.index(self._selected)
        del items[where]
        self._edit(items, items[min(where, len(items) - 1)] if items else None)

    def _move(self, by: int) -> None:
        assert self._selected
        items = list(self._actions.items)
        where = items.index(self._selected)
        items.insert(where + by, items.pop(where))
        self._edit(items, self._selected)
        if not (self._up_button if by < 0 else self._down_button).isEnabled():
            # Or the focus would go to the opposite button, and the same key would undo this.
            self._tree.setFocus()

    def _replace_selected(self, new: ListedAction) -> None:
        self._edit([new if item is self._selected else item for item in self._actions.items], new)

    def _edit(self, items: Sequence[ListedAction], selected: ListedAction | None) -> None:
        self._selected = selected
        self._actions.edit(items)

    def _selection_changed(self) -> None:
        rows = [self._tree.indexOfTopLevelItem(item) for item in self._tree.selectedItems()]
        self._selected = self._actions.items[rows[0]] if rows else None
        self._form.edit(self._selected)
        self._show_what_can_be_done()

    # Running

    def _run_all(self) -> None:
        self._run(self._actions.items, self._run_all_button)

    def _run_selected(self) -> None:
        assert self._selected
        self._run([self._selected], self._run_selected_button)

    def _run(self, items: Sequence[ListedAction], pressed: QPushButton) -> None:
        actions = [item.action for item in items if item.action is not None]
        assert len(actions) == len(items)
        # First, because the whole run may be over before `run` returns.
        self._running, self._pressed = items, pressed
        try:
            self._runner.run(actions, self._countdown.value())
        except Busy as refusal:
            self._running, self._pressed = (), None
            self._last_end = str(refusal)
            self._show_what_can_be_done()

    def _started(self) -> None:
        if self._running:
            self._results.clear()
            self._last_end = ""
            self._show_list()

    def _finished_one(self, number: int, result: ActionResult) -> None:
        if not self._running:
            return
        if result.ok:
            note = f". {result.note}" if result.note else ""
            shown: _Result = (f"Done in {result.duration_s:.2f} s{note}", DONE)
        else:
            shown = (f"Failed: {result.error}", FAILED)
        self._results[self._running[number - 1]] = shown
        self._show_list()

    def _ended(self, end: RunEnd) -> None:
        if not self._running:
            return
        ran, self._running = self._running, ()
        how = end.how.capitalize()
        reason = f": {end.reason}" if end.reason else ""
        where = ""
        if end.number is not None:
            blamed = ran[end.number - 1]
            self._results[blamed] = (how + reason, STOPPED if end.how == "stopped" else FAILED)
            if blamed in self._actions.items:  # It may have been edited since.
                where = f" in Action {self._actions.items.index(blamed) + 1}"
        for item in ran:
            self._results.setdefault(item, (NOT_REACHED, None))
        self._last_end = f"{how}{where}{reason}"
        self._show_list()
        if self._pressed:
            self._pressed.setFocus()  # It lost it by being disabled during the run.
            self._pressed = None

    # Showing it all

    def _list_changed(self) -> None:
        items = self._actions.items
        if self._selected not in items:
            self._selected = items[0] if items else None
        if items != self._listed:  # And not only saved.
            # It may name an Action by a number that is now another's.
            self._last_end = ""
        self._listed = items
        if self._apps.apps is None and any("app" in item.fields for item in items):
            self._apps.read()
        self._show_list()

    def _show_list(self) -> None:
        items = self._actions.items
        with QSignalBlocker(self._tree):
            while self._tree.topLevelItemCount() > len(items):
                self._tree.takeTopLevelItem(self._tree.topLevelItemCount() - 1)
            while self._tree.topLevelItemCount() < len(items):
                number = self._tree.topLevelItemCount() + 1
                self._tree.addTopLevelItem(QTreeWidgetItem([str(number)]))
            if self._selected is None:
                self._tree.setCurrentIndex(QModelIndex())
            for number, item in enumerate(items):
                row = self._tree.topLevelItem(number)
                assert row
                self._show_row(row, item)
                if item is self._selected:
                    self._tree.setCurrentItem(row)
        self._form.edit(self._selected)
        self._show_what_can_be_done()

    def _show_row(self, row: QTreeWidgetItem, item: ListedAction) -> None:
        words, icon = self._results.get(item, ("", None))
        if item.action is None:
            words, icon = "Has a mistake", MISTAKE
        elif words in ("", NOT_REACHED) and (on_this_pc := self._apps.mistakes(item.fields)):
            field, problem = on_this_pc[0]
            what, *names = problem.splitlines()
            words, icon = " ".join([f"{field}: {what}", ", ".join(names)]).strip(), MISTAKE
        row.setText(SUMMARY, summary(item))
        row.setText(RESULT, words)
        row.setData(
            RESULT,
            Qt.ItemDataRole.DecorationRole,
            self.style().standardIcon(icon) if icon is not None else None,
        )

    def _show_what_can_be_done(self) -> None:
        items = self._actions.items
        selected = self._selected
        for button in (self._duplicate_button, self._remove_button):
            button.setEnabled(selected is not None)
        self._up_button.setEnabled(selected is not None and selected is not items[0])
        self._down_button.setEnabled(selected is not None and selected is not items[-1])
        free = self._guard.refusal is None
        self._run_all_button.setEnabled(free and bool(self._actions.actions))
        self._run_selected_button.setEnabled(
            free and selected is not None and selected.action is not None
        )
        mistaken = [str(n) for n, item in enumerate(items, start=1) if item.action is None]
        mistakes = (
            f"Correct the mistakes in Action {', '.join(mistaken)} to run the whole list"
            if mistaken
            else ""
        )
        said = [self._guard.refusal, self._last_end, mistakes]
        self._status.setText("\n".join(filter(None, said)))


def _button(text: str, press: Callable[[], None]) -> QPushButton:
    button = QPushButton(text)
    button.clicked.connect(lambda: press())
    return button
