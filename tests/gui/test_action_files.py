"""The controls for Action files, used as a person does in the Actions View."""

import json
import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import pytest
from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QListView,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTreeWidget,
)

from ghostcrawler import ClickAction, FakeMouseBackend, MoveAction, TypeAction
from ghostcrawler.action_file import read_actions
from ghostcrawler.actions import Action
from ghostcrawler.cli import main
from ghostcrawler.gui import action_files
from ghostcrawler.gui.action_files import ActionFiles
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.shared import ActionList, ListedAction, Shared
from ghostcrawler.gui.window import MainWindow

EXAMPLE = Path(__file__).parents[2] / "examples" / "moves.yaml"
MOVE, CLICK = MoveAction(x=1, y=2, duration_s=0.5), ClickAction()
OWN = Qt.FindChildOption.FindDirectChildrenOnly
"""Not those of its dialogs, which Qt deletes a little later."""
PASSWORD = "hunter2 # not a comment"


class Dialogs:
    """Answers the dialogs that open, in the order given, and keeps what each one said.

    One that no answer is left for is cancelled, and fails the test.
    """

    def __init__(self) -> None:
        self.said: list[str] = []
        self.suggested: list[str] = []
        """The name that each file chooser started with."""
        self.unexpected: list[str] = []
        self._answers: list[str | Path] = []
        self._timer = QTimer(interval=5, singleShot=True)
        self._timer.timeout.connect(self._look)
        self._timer.start()

    def answer(self, *answers: str | Path) -> None:
        """Each is a button to press, or a file to choose."""
        self._answers += answers

    def finish(self) -> None:
        self._timer.stop()
        assert (self.unexpected, self._answers) == ([], [])

    def _look(self) -> None:
        self._timer.start()  # First, as an answer may open another dialog before it returns.
        dialog = QApplication.activeModalWidget()
        if not isinstance(dialog, QDialog):
            return
        if isinstance(dialog, QFileDialog):
            [entry] = dialog.findChildren(QLineEdit, "fileNameEdit")
            words = entry.text()
        elif isinstance(dialog, QMessageBox):
            words = dialog.text()
        else:
            texts = [each.text() for each in dialog.findChildren(QLabel)]
            texts += [each.toPlainText() for each in dialog.findChildren(QPlainTextEdit)]
            words = "\n".join(texts)
        answer = self._answers.pop(0) if self._answers else None
        if isinstance(dialog, QFileDialog) != isinstance(answer, Path) or answer is None:
            self.unexpected.append(f"{answer} for {type(dialog).__name__}: {words}")
            dialog.reject()
            return
        [box] = dialog.findChildren(QDialogButtonBox)
        if isinstance(answer, Path):
            self.suggested.append(words)
            # Otherwise the chooser would stay at the file that it suggested.
            for files in dialog.findChildren(QListView, "listView"):
                files.clearSelection()
            entry.setText(str(answer))
            box.buttons()[0].click()
            return
        self.said.append(words)
        [button] = [each for each in box.buttons() if each.text().replace("&", "") == answer]
        button.click()


@pytest.fixture
def dialogs() -> Iterator[Dialogs]:
    native = Qt.ApplicationAttribute.AA_DontUseNativeDialogs
    before = QApplication.testAttribute(native)
    QApplication.setAttribute(native)
    dialogs = Dialogs()
    yield dialogs
    dialogs.finish()
    QApplication.setAttribute(native, before)


class Used:
    def __init__(self, shared: Shared, window: MainWindow) -> None:
        self.actions: ActionList = shared.actions
        self.window = window
        self.view = ActionsView(shared)
        window.add_view(self.view)
        window.show()
        window.activateWindow()
        [self.files] = self.view.findChildren(ActionFiles)

    def press(self, name: str) -> None:
        [button] = [
            each
            for each in self.files.findChildren(QPushButton, options=OWN)
            if each.text().replace("&", "") == name
        ]
        button.click()

    @property
    def shown(self) -> str:
        labels = self.files.findChildren(QLabel, options=OWN)
        return "\n".join(each.text() for each in labels if each.isVisible())

    def edit(self, *actions: Action) -> None:
        self.actions.edit(map(ListedAction.of, actions))


@pytest.fixture
def used(shared: Shared, empty_window: MainWindow, dialogs: Dialogs) -> Used:
    return Used(shared, empty_window)


def write(file: Path, text: str) -> Path:
    file.write_text(text, encoding="utf-8")
    return file


def test_the_example_opens_and_is_saved_under_another_name(
    used: Used, dialogs: Dialogs, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = tmp_path / "copy.yaml"
    before = EXAMPLE.read_bytes()
    dialogs.answer(EXAMPLE, copy)

    used.press("Open...")
    opened = used.actions.actions
    name_when_opened = used.shown
    used.press("Save as...")

    assert opened == read_actions(before) == read_actions(copy.read_bytes())
    assert name_when_opened == "moves.yaml" and used.shown == "copy.yaml"
    assert EXAMPLE.read_bytes() == before
    assert not used.actions.has_unsaved_changes
    assert main(["run", str(copy), "--check"], FakeMouseBackend()) == 0
    assert "No mistakes found in 4 Actions" in capsys.readouterr().out


def test_a_name_without_an_ending_gets_yaml(used: Used, dialogs: Dialogs, tmp_path: Path) -> None:
    used.edit(MOVE)
    dialogs.answer(tmp_path / "list")

    used.press("Save")

    assert read_actions((tmp_path / "list.yaml").read_bytes()) == [MOVE]


def test_save_writes_to_the_open_file_without_asking(
    used: Used, dialogs: Dialogs, tmp_path: Path
) -> None:
    file = write(tmp_path / "list.yaml", "actions: [{type: click}]")
    dialogs.answer(file)
    used.press("Open...")
    used.edit(MOVE, TypeAction(text="grüß dich 🙂"))

    used.press("Save")

    assert read_actions(file.read_bytes()) == [MOVE, TypeAction(text="grüß dich 🙂")]
    assert list(tmp_path.iterdir()) == [file]


def test_cancelling_a_file_chooser_changes_nothing(
    used: Used, dialogs: Dialogs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    used.edit(MOVE)
    items = used.actions.items
    monkeypatch.setattr(QFileDialog, "exec", lambda _: QDialog.DialogCode.Rejected)
    dialogs.answer("Discard")

    used.press("Save as...")
    used.press("Open...")

    assert used.actions.items == items and used.actions.has_unsaved_changes
    assert list(tmp_path.iterdir()) == []


# JSON


@pytest.mark.parametrize("name", ["list.json", "list.JSON", "json_inside.yaml"])
def test_a_json_file_opens_and_is_saved_as_yaml_only_under_a_new_name(
    used: Used, dialogs: Dialogs, tmp_path: Path, name: str
) -> None:
    text = json.dumps({"actions": [{"type": "click"}]})
    file = write(tmp_path / name, text)
    new = tmp_path / "new.yaml"
    dialogs.answer(file)
    used.press("Open...")
    assert used.actions.actions == [CLICK]
    used.edit(MOVE)

    dialogs.answer(file, "Yes", "OK")  # The same name, although the chooser asks about it.
    used.press("Save")
    assert file.read_text() == text and used.actions.has_unsaved_changes
    assert "new name" in dialogs.said[-1]

    dialogs.answer(new)
    used.press("Save")
    assert file.read_text() == text
    assert read_actions(new.read_bytes()) == [MOVE]
    assert used.shown == "new.yaml"
    if name != "json_inside.yaml":
        assert dialogs.suggested[1:] == ["list.yaml"] * 2


# Mistakes in a file


def test_every_mistake_in_a_file_is_listed_and_the_list_stays(
    used: Used, dialogs: Dialogs, tmp_path: Path
) -> None:
    used.actions.load([MOVE])
    items = used.actions.items
    bad = write(
        tmp_path / "bad.yaml",
        "actions:\n- {type: move, x: ten, y: up}\n- {type: hold, hold_s: -1}\n- {type: click, z: 1}\n",
    )
    dialogs.answer(bad, "Close")

    used.press("Open...")

    [said] = dialogs.said
    lines = said.splitlines()
    assert "bad.yaml" in lines[0]
    assert [line.rsplit(": ", 1)[0] for line in lines[-4:]] == [
        "Action 1: x",
        "Action 1: y",
        "Action 2: hold_s",
        "Action 3: z",
    ]
    assert used.actions.items == items
    assert used.shown == "No file open"


def test_unsaved_changes_survive_a_file_that_cannot_be_opened(
    used: Used, dialogs: Dialogs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    used.edit(MOVE)
    items = used.actions.items

    def refuse(self: Path) -> bytes:
        raise PermissionError("it is locked")

    file = write(tmp_path / "locked.yaml", "actions: [{type: click}]")
    monkeypatch.setattr(Path, "read_bytes", refuse)
    dialogs.answer("Discard", file, "OK")

    used.press("Open...")

    assert "locked.yaml" in dialogs.said[-1] and "it is locked" in dialogs.said[-1]
    assert used.actions.items == items and used.actions.has_unsaved_changes


@pytest.mark.parametrize(
    "action",
    [
        "{type: type, text: !hunter2!x}",
        "{type: type, text: !hunter2}",
        "{type: type, text: *hunter2}",
        "{type: type, text: !!int hunter2}",
        "{type: type, text: !!bool hunter2}",
        "{type: type, text: {hunter2, hunter2}}",
        "{type: type, text: hunter2, words_per_minute: hunter2}",
        "{type: hunter2}",
        "{type: hunt}\n- {type: hunter2}",
        '{type: "hunter2\\n, hunter2"}',
        "{type: type, text: hunter2: x}",
    ],
)
def test_mistakes_are_explained_without_showing_text_to_type(
    used: Used, dialogs: Dialogs, tmp_path: Path, action: str, caplog: pytest.LogCaptureFixture
) -> None:
    file = write(tmp_path / "bad.yaml", f"actions:\n- {action}\n")
    dialogs.answer(file, "Close")

    with caplog.at_level(logging.DEBUG):
        used.press("Open...")

    [said] = dialogs.said
    assert len(said.splitlines()) >= 2  # What it is about, and the mistake.
    assert "hunter2" not in said + caplog.text and "er2" not in said


# Saving over comments


def open_and_edit(used: Used, dialogs: Dialogs, file: Path) -> None:
    dialogs.answer(file)
    used.press("Open...")
    used.edit(MOVE)


@pytest.mark.parametrize(
    "text",
    [
        "# At the top\nactions: [{type: click}]",
        "actions:\n- type: click # Beside\n",
        "actions:\n- type: click\n# At the end",
        "actions:\n- type: type\n  text: | # In the header\n    a\n",
        "actions:\n- type: type\n  text: |\n    a\n  # After a block\n",
        "\ufeffactions:\n- type: type\n  text: 🙂 # After more than the letters of English\n",
        "actions: [{type: click}]\r\n... # After the end\r\n",
    ],
)
@pytest.mark.parametrize("button", ["Save", "Cancel"])
def test_saving_over_a_file_with_comments_asks_first(
    used: Used, dialogs: Dialogs, tmp_path: Path, text: str, button: str
) -> None:
    file = tmp_path / "list.yaml"
    file.write_bytes(text.encode())
    open_and_edit(used, dialogs, file)
    dialogs.answer(button)

    used.press("Save")

    assert "list.yaml" in dialogs.said[0] and "comments" in dialogs.said[0]
    saved = button == "Save"
    assert (file.read_bytes() != text.encode()) == saved
    assert used.actions.has_unsaved_changes != saved


@pytest.mark.parametrize(
    "text",
    [
        "actions: [{type: click}]",
        "actions:\n- type: type\n  text: 'a # b'\n",
        'actions:\n- type: type\n  text: "a\n    # b"\n',
        "actions:\n- type: type\n  text: a#b\n",
        "actions:\n- type: type\n  text: |\n    a\n    # b\n",
        "actions:\n- type: type\n  text: >-\n    # b\n",
    ],
)
def test_a_hash_inside_a_text_is_not_a_comment(
    used: Used, dialogs: Dialogs, tmp_path: Path, text: str
) -> None:
    file = write(tmp_path / "list.yaml", text)
    open_and_edit(used, dialogs, file)

    used.press("Save")

    assert read_actions(file.read_bytes()) == [MOVE]
    assert dialogs.said == []


def test_the_comments_that_count_are_those_on_the_disk_now(
    used: Used, dialogs: Dialogs, tmp_path: Path
) -> None:
    file = write(tmp_path / "list.yaml", "actions: [{type: click}]")
    open_and_edit(used, dialogs, file)
    write(file, "# Added in Notepad\nactions: [{type: click}]")
    dialogs.answer("Cancel")
    used.press("Save")
    assert len(dialogs.said) == 1

    write(file, "actions: [{type: click}]")
    used.press("Save")
    assert len(dialogs.said) == 1


@pytest.mark.parametrize("text", ["# Mine\nactions: [", "actions: [\n# Mine\n'"])
def test_comments_in_another_file_that_is_replaced_count_too_even_if_it_is_damaged(
    used: Used, dialogs: Dialogs, tmp_path: Path, text: str
) -> None:
    other = write(tmp_path / "other.yaml", text)
    used.edit(MOVE)
    dialogs.answer(other, "Yes", "Cancel")

    used.press("Save as...")

    assert "comments" in dialogs.said[-1]
    assert other.read_text() == text
    assert used.shown == "Unsaved changes, not in a file yet"


# Text to type


def test_saving_text_to_type_notes_that_it_is_plain_text_without_showing_it(
    used: Used, dialogs: Dialogs, tmp_path: Path
) -> None:
    file = tmp_path / "list.yaml"
    used.edit(MOVE, TypeAction(text=PASSWORD))
    dialogs.answer(file)

    used.press("Save")

    assert "plain text" in used.shown and "hunter2" not in used.shown
    assert "hunter2" in file.read_text()

    used.edit(MOVE)
    used.press("Save")
    assert "plain text" not in used.shown
    assert dialogs.said == []


# What cannot be saved


def test_a_list_with_mistakes_or_nothing_in_it_is_explained_and_not_saved(
    used: Used, dialogs: Dialogs
) -> None:
    dialogs.answer("OK", "OK")

    used.press("Save")
    used.actions.edit([ListedAction.of(MOVE), ListedAction({"type": "move", "x": "ten"}, None)])
    used.press("Save as...")

    assert "no Actions" in dialogs.said[0]
    assert "Action 2" in dialogs.said[1] and "Action 1" not in dialogs.said[1]
    assert used.actions.has_unsaved_changes


@pytest.mark.parametrize("fails", ["replace", "write"])
def test_a_failed_save_is_explained_and_leaves_everything_as_it_was(
    used: Used,
    dialogs: Dialogs,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fails: str,
) -> None:
    text = "actions: [{type: click}]"
    file = write(tmp_path / "list.yaml", text)
    open_and_edit(used, dialogs, file)

    def refuse(*_: object) -> None:
        raise OSError("the disk is full")

    if fails == "replace":
        monkeypatch.setattr(Path, "replace", refuse)
    else:

        def make_full(**how: Any) -> Any:
            unfinished = NamedTemporaryFile(**how)
            unfinished.write = refuse  # type: ignore[method-assign, assignment]
            return unfinished

        monkeypatch.setattr(action_files, "NamedTemporaryFile", make_full)
    dialogs.answer("OK")

    used.press("Save")

    assert "list.yaml" in dialogs.said[0] and "the disk is full" in dialogs.said[0]
    assert file.read_text() == text
    assert list(tmp_path.iterdir()) == [file]
    assert used.actions.has_unsaved_changes
    assert used.shown == "Unsaved changes in list.yaml"


def test_a_failed_save_under_another_name_keeps_the_open_file(
    used: Used, dialogs: Dialogs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = write(tmp_path / "list.yaml", "actions: [{type: click}]")
    open_and_edit(used, dialogs, file)

    def refuse(*_: object) -> None:
        raise PermissionError("not allowed")

    monkeypatch.setattr(Path, "replace", refuse)
    dialogs.answer(tmp_path / "other.yaml", "OK")

    used.press("Save as...")

    assert used.shown == "Unsaved changes in list.yaml"
    assert list(tmp_path.iterdir()) == [file]


# Unsaved changes


def test_every_kind_of_edit_is_noticed_and_forgotten_after_a_save(
    used: Used, dialogs: Dialogs, tmp_path: Path
) -> None:
    file = write(tmp_path / "list.yaml", "actions: [{type: click}, {type: move, x: 1, y: 2}]")
    dialogs.answer(file)
    used.press("Open...")
    [tree] = used.view.findChildren(QTreeWidget)

    def press(name: str) -> None:
        [button] = [each for each in used.view.findChildren(QPushButton) if each.text() == name]
        button.click()

    def add() -> None:
        [button] = [each for each in used.view.findChildren(QPushButton) if each.text() == "Add"]
        [click] = [each for each in button.menu().actions() if each.text() == "Click"]
        click.trigger()

    def fill_in() -> None:
        [field] = [
            each for each in used.view.findChildren(QLineEdit) if each.accessibleName() == "Seed"
        ]
        QTest.keyClicks(field, "7")

    edits: list[Callable[[], None]] = [
        add,
        fill_in,
        lambda: press("Duplicate"),
        lambda: press("Move up"),
        lambda: press("Move down"),
        lambda: press("Remove"),
    ]
    for number, edit in enumerate(edits):
        assert used.shown == "list.yaml", f"before edit {number}"
        edit()
        assert used.shown == "Unsaved changes in list.yaml", f"after edit {number}"
        used.press("Save")
        assert read_actions(file.read_bytes()) == used.actions.actions
    assert used.shown == "list.yaml"
    assert tree.topLevelItemCount() == 3


@pytest.mark.parametrize("name", ["New", "Open..."])
def test_new_and_open_ask_before_unsaved_changes_are_lost(
    used: Used, dialogs: Dialogs, tmp_path: Path, name: str
) -> None:
    file = write(tmp_path / "list.yaml", "actions: [{type: click}]")
    used.edit(MOVE)
    items = used.actions.items

    dialogs.answer("Cancel")
    used.press(name)
    assert used.actions.items == items and used.actions.has_unsaved_changes

    dialogs.answer("Discard", *([file] if name == "Open..." else []))
    used.press(name)
    assert used.actions.actions == ([CLICK] if name == "Open..." else [])
    assert not used.actions.has_unsaved_changes

    used.press("New")  # Nothing would be lost now, so it does not ask.
    assert len(dialogs.said) == 2
    assert used.shown == "No file open"


def test_new_forgets_the_file_so_that_saving_does_not_overwrite_it(
    used: Used, dialogs: Dialogs, tmp_path: Path
) -> None:
    file = write(tmp_path / "list.yaml", "actions: [{type: click}]")
    dialogs.answer(file, tmp_path / "new.yaml")
    used.press("Open...")
    used.press("New")
    used.edit(MOVE)

    used.press("Save")

    assert read_actions(file.read_bytes()) == [CLICK]
    assert read_actions((tmp_path / "new.yaml").read_bytes()) == [MOVE]


def wait_until(done: Callable[[], bool]) -> None:
    loop = QEventLoop()
    look = QTimer(interval=5)
    look.timeout.connect(lambda: loop.quit() if done() else None)
    look.start()
    QTimer.singleShot(5000, loop.quit)
    loop.exec()
    look.stop()
    assert done()


def test_the_usual_keys_work(used: Used, dialogs: Dialogs, tmp_path: Path) -> None:
    file = write(tmp_path / "list.yaml", "actions: [{type: click}]")
    control = Qt.KeyboardModifier.ControlModifier

    def press(key: Qt.Key, modifier: Qt.KeyboardModifier) -> None:
        # Without a display, closing a dialog does not bring back the window behind it.
        used.window.activateWindow()
        QApplication.processEvents()
        QTest.keyClick(used.window, key, modifier)

    # A button that is pressed by its keys shows that for a moment first.
    dialogs.answer(file)
    press(Qt.Key.Key_O, control)
    wait_until(lambda: used.actions.actions == [CLICK])
    used.edit(MOVE)
    press(Qt.Key.Key_S, control)
    wait_until(lambda: not used.actions.has_unsaved_changes)
    assert read_actions(file.read_bytes()) == [MOVE]
    dialogs.answer(tmp_path / "other.yaml")
    press(Qt.Key.Key_S, control | Qt.KeyboardModifier.ShiftModifier)
    wait_until(lambda: used.shown == "other.yaml")
    press(Qt.Key.Key_N, control)
    wait_until(lambda: used.actions.items == ())
