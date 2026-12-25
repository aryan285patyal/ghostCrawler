"""The controls for opening and saving Action files."""

import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml
from pydantic import ValidationError
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ghostcrawler.action_file import ActionFileError, read_actions, write_actions
from ghostcrawler.actions import Action
from ghostcrawler.gui.shared import ActionList

OPEN_FILTER = "Action files (*.yaml *.yml *.json);;All files (*)"
SAVE_FILTER = "Action files (*.yaml *.yml);;All files (*)"
PLAIN_TEXT_NOTE = (
    "The saved file has text to type, or something to open. It is stored as plain text, "
    "so anyone who can open the file can read it."
)


class ActionFiles(QWidget):
    """A row of controls at the top of the Actions View. It needs only the list they share."""

    def __init__(self, actions: ActionList) -> None:
        super().__init__()
        self._actions = actions
        self._path: Path | None = None
        """The open file, which Save writes to. None if the list is not from a file."""
        self._state = QLabel()
        self._state.setTextFormat(Qt.TextFormat.PlainText)
        # So that a long name is cut off, rather than making the window wider.
        self._state.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._note = QLabel(PLAIN_TEXT_NOTE)
        self._note.setWordWrap(True)
        self._note.hide()
        row = QHBoxLayout()
        for text, keys, press in (
            ("New", "Ctrl+N", self._new),
            ("Open...", "Ctrl+O", self._open),
            ("Save", "Ctrl+S", self._save),
            ("Save as...", "Ctrl+Shift+S", self._save_as),
        ):
            row.addWidget(_button(text, keys, press))
        row.addWidget(self._state, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addWidget(self._note)
        actions.changed.connect(self._show_state)
        self._show_state()

    def _new(self) -> None:
        if self._may_discard_changes():
            self._now_in(None)
            self._actions.load([])

    def _open(self) -> None:
        if not self._may_discard_changes():
            return
        path = self._choose_file(to_save=False)
        if path is None:
            return
        try:
            actions = read_actions(path.read_bytes())
        except OSError as failure:
            self._tell(f"Could not open {path}: {failure}")
        except ActionFileError as mistakes:
            self._list_mistakes(path, _without_values(mistakes))
        else:
            self._now_in(path)
            self._actions.load(actions)

    def _save(self) -> None:
        if (actions := self._actions_to_save()) is None:
            return
        try:
            is_json = self._path is not None and _is_json(self._path, _contents(self._path))
        except OSError as failure:
            self._tell(f"Could not save {self._path}: {failure}")
            return
        if self._path is None or is_json:
            self._save_under_another_name(actions)
        else:
            self._write(actions, self._path)

    def _save_as(self) -> None:
        if (actions := self._actions_to_save()) is not None:
            self._save_under_another_name(actions)

    def _actions_to_save(self) -> Sequence[Action] | None:
        """Every Action, or None once the user has been told why they cannot be saved."""
        actions = self._actions.actions
        if actions:
            return actions
        items = self._actions.items
        mistaken = [str(n) for n, item in enumerate(items, start=1) if item.action is None]
        self._tell(
            f"Correct the mistakes in Action {', '.join(mistaken)} before saving the list."
            if mistaken
            else "There are no Actions to save. An Action file must have at least one."
        )
        return None

    def _save_under_another_name(self, actions: Sequence[Action]) -> None:
        path = self._choose_file(to_save=True)
        if path is not None:
            self._write(actions, path)

    def _write(self, actions: Sequence[Action], path: Path) -> None:
        try:
            old = _contents(path)
            if _is_json(path, old):
                self._tell(
                    f"{path.name} is a JSON file, and Action files are saved as YAML. "
                    "Choose a new name that ends in .yaml."
                )
                return
            if _has_comments(old) and not self._ask(
                f"{path.name} has comments, which are lost if you save over it. Save anyway?",
                QMessageBox.StandardButton.Save,
            ):
                return
            _swap_in(path, write_actions(actions).encode())
        except OSError as failure:
            self._tell(f"Could not save {path}: {failure}")
            return
        self._now_in(path)
        self._note.setVisible(any(map(_has_private_text, actions)))
        self._actions.mark_saved()

    def _now_in(self, path: Path | None) -> None:
        self._path = path
        self._note.hide()

    def _show_state(self) -> None:
        name = self._path.name if self._path else ""
        if self._actions.has_unsaved_changes:
            state = f"Unsaved changes in {name}" if name else "Unsaved changes, not in a file yet"
        else:
            state = name or "No file open"
        self._state.setText(state)
        self._state.setToolTip(str(self._path or ""))

    # Dialogs

    def _choose_file(self, to_save: bool) -> Path | None:
        dialog = QFileDialog(self, "Save Action file" if to_save else "Open Action file")
        if self._path:
            dialog.setDirectory(str(self._path.parent))
        if to_save:
            dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)  # Which asks to replace.
            dialog.setFileMode(QFileDialog.FileMode.AnyFile)
            dialog.setNameFilter(SAVE_FILTER)
            dialog.setDefaultSuffix("yaml")
            if self._path:
                is_json = self._path.suffix.lower() == ".json"
                name = self._path.with_suffix(".yaml") if is_json else self._path
                dialog.selectFile(name.name)
        else:
            dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
            dialog.setNameFilter(OPEN_FILTER)
        chosen = dialog.exec() == QDialog.DialogCode.Accepted
        path = Path(dialog.selectedFiles()[0]) if chosen else None
        dialog.deleteLater()
        return path

    def _may_discard_changes(self) -> bool:
        return not self._actions.has_unsaved_changes or self._ask(
            "There are unsaved changes in the list of Actions. Go on and lose them?",
            QMessageBox.StandardButton.Discard,
        )

    def _ask(self, question: str, yes: QMessageBox.StandardButton) -> bool:
        cancel = QMessageBox.StandardButton.Cancel
        return self._message(question, yes | cancel, cancel) == yes

    def _tell(self, problem: str) -> None:
        ok = QMessageBox.StandardButton.Ok
        self._message(problem, ok, ok)

    def _message(
        self,
        text: str,
        buttons: QMessageBox.StandardButton,
        default: QMessageBox.StandardButton,
    ) -> int:
        box = QMessageBox(QMessageBox.Icon.Warning, "Action files", text, buttons, self)
        box.setTextFormat(Qt.TextFormat.PlainText)  # A file's name may look like formatting.
        box.setDefaultButton(default)
        answer = box.exec()
        box.deleteLater()
        return answer

    def _list_mistakes(self, path: Path, mistakes: str) -> None:
        """Not a message box, because that cannot scroll and there may be hundreds."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Action files")
        dialog.resize(600, 300)
        heading = QLabel(f"{path.name} was not opened, because it has mistakes:")
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setWordWrap(True)
        listed = QPlainTextEdit(mistakes)
        listed.setReadOnly(True)
        listed.setTabChangesFocus(True)
        listed.setAccessibleName("Mistakes")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        layout.addWidget(heading)
        layout.addWidget(listed)
        layout.addWidget(buttons)
        dialog.exec()
        dialog.deleteLater()


def _button(text: str, keys: str, press: Callable[[], None]) -> QPushButton:
    button = QPushButton(text)
    button.setShortcut(keys)
    button.setToolTip(keys)
    button.clicked.connect(lambda: press())
    return button


def _contents(path: Path) -> bytes:
    """What the file has now, or nothing if there is no such file."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return b""


def _is_json(path: Path, contents: bytes) -> bool:
    if path.suffix.lower() == ".json":
        return True
    try:
        return isinstance(json.loads(contents), dict)
    except (ValueError, RecursionError):
        return False


def _has_comments(contents: bytes) -> bool:
    """Whether a YAML file has any. A # inside a text is not one."""
    encoding = "utf-16" if contents.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8"
    text = contents.decode(encoding, errors="replace")
    # PyYAML leaves comments out, so they are in what it skips between two tokens.
    end = 0
    try:
        for token in yaml.scan(text):
            if "#" in text[end : token.start_mark.index]:
                return True
            end = token.end_mark.index
            if isinstance(token, yaml.ScalarToken) and token.style in ("|", ">"):
                # The line that a block of text begins with can end in a comment.
                if "#" in text[token.start_mark.index : end].splitlines()[0]:
                    return True
    except yaml.YAMLError:
        # From a mistake on, only a line that starts with # is sure to be one.
        return re.search(r"^\s*#", text[end:], re.MULTILINE) is not None
    return False


def _swap_in(path: Path, contents: bytes) -> None:
    """Write beside the file and then swap it in, so that a failure leaves the old one whole."""
    path = path.resolve()  # Or a link would be replaced, and not the file it leads to.
    with NamedTemporaryFile(dir=path.parent, suffix=".new", delete=False) as unfinished:
        new = Path(unfinished.name)
        try:
            unfinished.write(contents)
            unfinished.close()
            new.replace(path)
        except BaseException:
            unfinished.close()
            new.unlink(missing_ok=True)
            raise


def _has_private_text(action: Action) -> bool:
    """Whether any field that has a value is kept out of the repr, as one that may be a password
    is."""
    fields = type(action).model_fields.items()
    return any(not info.repr and getattr(action, name) is not None for name, info in fields)


def _without_values(mistakes: ActionFileError) -> str:
    """The message, without the few values it would repeat, which may be a text to type."""
    message = str(mistakes)
    cause = mistakes.__cause__ or mistakes.__context__
    if isinstance(cause, ValidationError):
        # Someone may have put the text where the type belongs.
        wrong = [p["ctx"]["tag"] for p in cause.errors() if p["type"] == "union_tag_invalid"]
        for value in sorted(wrong, key=len, reverse=True):  # As one may be the start of another.
            message = message.replace(f", not {value}", "")
    elif isinstance(cause, yaml.MarkedYAMLError):
        line, _, _ = message.partition(": ")
        if "tag handle" in message:
            message = f"{line}: text that starts with *, ! or & must be in quotes"
        elif type(cause) is yaml.MarkedYAMLError:  # Not one of PyYAML's own.
            message = f"{line}: a field is given twice in the same place"
    elif isinstance(cause, (ValueError, LookupError, TypeError, AttributeError)):
        message = "The file has a value that cannot be read"
    return message
