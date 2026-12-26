"""The form for one Action, built from the fields of its model, whatever kind it is."""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from types import UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, ValidationError
from pydantic.fields import FieldInfo
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent, QKeySequence, QShowEvent, QWheelEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ghostcrawler import actions
from ghostcrawler.figures import FIGURE_CHOICES
from ghostcrawler.gui.app_controls import (
    SearchLine,
    SizeControl,
    choose_file,
    offer_apps,
    offer_profiles,
    size_in_words,
)
from ghostcrawler.gui.apps_on_pc import AppsOnPC
from ghostcrawler.gui.shared import ListedAction, PickedPoint, PointPicker
from ghostcrawler.open_with import checked, shown
from ghostcrawler.settings import AppsSettings, Button, FigureName, KeyboardSettings, MouseSettings
from ghostcrawler.settings_file import (
    SettingsFileError,
    load_apps_settings,
    load_keyboard_settings,
    load_settings,
)
from ghostcrawler.validation import plain_message

POINT = ("x", "y")
"""The fields that share one control."""
DESKTOP = "desktop"
"""What a point counts from if nothing is chosen."""
MEASURED_FROM = "from"
"""The field that says what a point counts from. It is part of the same control."""
UNITS = ("s", "px")
"""What a field's name may end in."""
TEXT_HEIGHT = 120
NUMBER = re.compile(r"[-+]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?")


def kinds_of_action() -> dict[str, str]:
    """The name of every kind of Action to show, by its type in the Action format."""
    return {name: name.replace("_", " ").capitalize() for name in _models()}


def new_action(kind: str) -> ListedAction:
    """An Action with every field blank, which is a mistake if it needs any."""
    fields = {"type": kind}
    action, _ = _check(fields)
    return ListedAction(fields, action)


def summary(item: ListedAction) -> str:
    """An Action in one line, with only the length of a text that may be a password."""
    kind = str(item.fields["type"])
    name = kinds_of_action()[kind]
    main, others = [name], []
    if any(axis in item.fields for axis in POINT):
        x, y = (_one_line(item.fields.get(axis, "?")) for axis in POINT)
        main.append(f"({x}, {y})")
    for field, info in _fields(_models()[kind]).items():
        if field in POINT or field not in item.fields:
            continue
        label, unit = _name_and_unit(field)
        value = _one_line(item.fields[field]) + (f" {unit}" if unit else "")
        if field == "with":
            others.append(f"with {_opened(item.fields[field])}")
        elif field == "size":
            others.append(f"size {_one_line(size_in_words(item.fields[field]))}")
        elif not info.repr:
            main.append(_length(item.fields[field]))
        elif label == name:  # A Hold's hold_s.
            main.append(value)
        else:
            others.append(f"{label.lower()} {value}")
    return ", ".join([" ".join(main), *others])


_Mistake = tuple[str, str]
"""The field it is in, or nothing if it is in no one field, and what is wrong."""


class ActionForm(QWidget):
    """Edits one Action. It never changes the list itself, but reports each edit as it is made."""

    edited = Signal(object)
    """The `ListedAction` to put in place of the one that was given or last reported."""

    def __init__(
        self,
        point_picker: PointPicker,
        gives_window: Callable[[], ListedAction | None] = lambda: None,
        apps: AppsOnPC | None = None,
    ) -> None:
        """gives_window is asked for the Open or Switch whose window the Action that is shown is
        carried out in. apps has what an Open or Switch can choose from. Nothing if None."""
        super().__init__()
        self._apps = apps or AppsOnPC()
        self._apps.changed.connect(self._show_apps)
        self._gives_window = gives_window
        self._point_picker = point_picker
        self._item: ListedAction | None = None
        self._settings: tuple[MouseSettings, KeyboardSettings, AppsSettings] | None = (
            MouseSettings(),
            KeyboardSettings(),
            AppsSettings(),
        )
        """The saved ones, read each time the form shows. None if they cannot be read."""
        self._mistakes: Sequence[_Mistake] = ()
        """What is wrong with the Action that is shown."""
        self._controls: dict[str, _Control] = {}
        self._rows = QFormLayout()
        """What the controls are in. Another for each Action."""
        self._errors: list[tuple[Sequence[str], QLabel]] = []
        """Where to show the mistakes in which fields."""
        self._filling = False
        """Whether controls are being filled in by the form and not by the user."""
        self._picking = False
        self._text_hidden = False
        self._settings_problem = _message()
        self._problem = _message()
        """For mistakes that belong to no one field."""
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._settings_problem)
        layout.addWidget(self._problem)
        layout.addWidget(self._scroll)
        self._build()

    def edit(self, item: ListedAction | None) -> None:
        """Show an Action to edit, or None. Does nothing if it is the one last reported."""
        if item is not self._item:
            self._item = item
            self._mistakes = _check(item.fields)[1] if item else ()
            self._build()

    def focus_first(self) -> None:
        """Go to the first field, for someone who has just added an Action."""
        for control in self._controls.values():
            if control.isVisibleTo(self):
                control.setFocus()
                return

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        problem = ""
        try:
            self._settings = load_settings(), load_keyboard_settings(), load_apps_settings()
        except SettingsFileError as failure:
            self._settings = None
            problem = str(failure)
        _say(self._settings_problem, problem)
        self._show_greys()
        self._read_apps()

    def _build(self) -> None:
        old = self._scroll.takeWidget()
        if old:
            old.hide()
            old.deleteLater()  # Not now, because one of its buttons may be what led here.
        self._controls, self._errors = {}, []
        content = QWidget()
        whole = QVBoxLayout(content)
        self._rows = rows = QFormLayout()
        whole.addLayout(rows)
        whole.addStretch()
        if self._item is None:
            rows.addRow(_message("Add an Action, or select one to edit it."))
        else:
            fields = _fields(self._model)
            if all(axis in fields for axis in POINT):
                self._add_point(rows, fields)
            for name, info in fields.items():
                if name not in self._controls:
                    self._add_field(rows, name, info)
            self._fill(self._item.fields)
            self._show_greys()
        self._scroll.setWidget(content)
        self._read_apps()

    @property
    def _model(self) -> type[BaseModel]:
        assert self._item
        return _models()[str(self._item.fields["type"])]

    def _add_field(self, rows: QFormLayout, name: str, info: FieldInfo) -> None:
        control = self._make_control(name, info)
        label = QLabel(_label(name))
        label.setBuddy(control)
        beside = QWidget()
        column = QVBoxLayout(beside)
        column.setContentsMargins(0, 0, 0, 0)
        if isinstance(control, SearchLine):
            control.list_wanted.connect(self._apps.read)
            row = QHBoxLayout()
            row.addWidget(control)
            row.addWidget(control.button)
            column.addLayout(row)
        else:
            column.addWidget(control)
        if not info.repr:
            hide = self._add_hiding(column, name, control)
            if name == "with":
                self._add_choosing_file(column, hide)
        self._add_error(column, [name])
        if not info.repr:
            column.addStretch()  # Otherwise Qt spreads the button and the text apart.
        rows.addRow(label, beside)

    def _add_point(self, rows: QFormLayout, fields: dict[str, FieldInfo]) -> None:
        beside = QWidget()
        column = QVBoxLayout(beside)
        column.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        for axis in POINT:
            control = self._make_control(axis, fields[axis])
            label = QLabel(_label(axis))
            label.setBuddy(control)
            row.addWidget(label)
            row.addWidget(control)
        pick = QPushButton("Pick...")
        pick.setAccessibleName("Pick a point")
        pick.clicked.connect(self._pick)
        row.addWidget(pick)
        column.addLayout(row)
        self._add_error(column, POINT)
        if MEASURED_FROM in fields:
            measured_from = self._make_control(MEASURED_FROM, fields[MEASURED_FROM])
            label = QLabel(_label(MEASURED_FROM))
            label.setBuddy(measured_from)
            row = QHBoxLayout()
            row.addWidget(label)
            row.addWidget(measured_from)
            row.addStretch()
            column.addLayout(row)
            self._add_error(column, [MEASURED_FROM])
        rows.addRow("Point", beside)

    def _make_control(self, name: str, info: FieldInfo) -> "_Control":
        control = self._app_control(name) or _control_for(info)
        if name == MEASURED_FROM and isinstance(control, _Choice):
            control.name_blank(DESKTOP)
        control.setAccessibleName(_label(name))
        control.setToolTip(f"{name} in an Action file")
        control.entered.connect(lambda value: self._enter(name, value))
        self._controls[name] = control
        return control

    def _app_control(self, name: str) -> "_Control | None":
        """The control of its own that a field of an Open or Switch has, if it has one."""
        if issubclass(self._model, actions.AppAction):
            if name in ("app", "profile"):
                return SearchLine()
            if name == "size":
                return SizeControl(_read_whole_number)
        return None

    def _read_apps(self) -> None:
        """Have the Apps ready to choose from, and show what is known meanwhile."""
        if "app" in self._controls:
            self._apps.read()
        self._show_apps()

    def _show_apps(self) -> None:
        """What can be chosen, and which names are wrong."""
        app, profile = self._controls.get("app"), self._controls.get("profile")
        if isinstance(app, SearchLine):
            offer_apps(app, self._apps)
        if isinstance(profile, SearchLine):
            assert self._item
            shown = offer_profiles(profile, self._item.fields.get("app"), self._apps)
            beside = profile.parentWidget()
            assert beside
            self._rows.setRowVisible(beside, shown)
        self._show_mistakes()

    def _add_choosing_file(self, column: QVBoxLayout, hide: QPushButton) -> None:
        button = QPushButton("Choose a file...")
        button.clicked.connect(self._choose_file)
        row = QHBoxLayout()
        row.addWidget(button)
        row.addStretch()
        column.addLayout(row)
        button.setVisible(not hide.isChecked())  # Last, or it would be a window of its own.
        hide.toggled.connect(button.setHidden)

    def _choose_file(self) -> None:
        controls = self._controls
        path = choose_file(self)
        if path and controls is self._controls:  # Otherwise another Action is shown by now.
            controls["with"].fill(path)

    def _add_error(self, column: QVBoxLayout, names: Sequence[str]) -> None:
        error = _message()
        column.addWidget(error)
        self._errors.append((names, error))

    def _add_hiding(self, column: QVBoxLayout, name: str, control: "_Control") -> QPushButton:
        """A button that hides what may be a password from anyone looking on."""
        button = QPushButton()
        button.setCheckable(True)
        button.setAccessibleName(f"Hide {_label(name).lower()}")
        length = _message()

        def show_or_hide(hide: bool) -> None:
            self._text_hidden = hide
            button.setText("Show" if hide else "Hide")
            control.setVisible(not hide)
            assert self._item
            _say(length, f"{_length(self._item.fields.get(name, ''))}, hidden" if hide else "")

        row = QHBoxLayout()
        row.addWidget(button)
        row.addWidget(length, 1)
        row.addStretch()
        column.insertLayout(0, row)
        button.setChecked(self._text_hidden)
        show_or_hide(self._text_hidden)
        button.toggled.connect(show_or_hide)
        return button

    def _pick(self) -> None:
        if self._picking:
            return
        controls = self._controls
        self._picking = True
        try:
            above = self._gives_window()
            if above:
                picked = self._point_picker.pick_below(above)
            else:
                point = self._point_picker.pick()
                picked = PickedPoint(point, in_window=False) if point else None
        finally:
            self._picking = False
        # Another Action may be shown by now, whose point this is not.
        if picked is None or controls is not self._controls:
            return
        measured_from = "window" if picked.in_window else None
        values = {"x": picked.point.x, "y": picked.point.y, MEASURED_FROM: measured_from}
        self._fill(values)
        assert self._item
        fields = {**self._item.fields, **values}
        if measured_from is None:
            del fields[MEASURED_FROM]
        self._report(fields)

    def _fill(self, values: Mapping[str, object]) -> None:
        self._filling = True
        for name, value in values.items():
            if name in self._controls:
                self._controls[name].fill(value)
        self._filling = False

    def _enter(self, name: str, value: object) -> None:
        if self._filling:
            return
        assert self._item
        if value == self._item.fields.get(name):
            return  # Such as choosing again what was chosen already.
        fields = {**self._item.fields, name: value}
        if value is None:
            del fields[name]
        self._report(fields)

    def _report(self, fields: dict[str, object]) -> None:
        action, self._mistakes = _check(fields)
        self._item = ListedAction(fields, action)
        self._show_apps()
        self.edited.emit(self._item)

    def _show_mistakes(self) -> None:
        mistakes = self._mistakes
        if self._item and "app" in self._controls:
            on_this_pc = self._apps.mistakes(self._item.fields)
            if self._apps.problem:
                on_this_pc = [("app", self._apps.problem), *on_this_pc]
            mistakes = [*mistakes, *on_this_pc]
        if self._item and sum(axis in self._item.fields for axis in POINT) == 1:
            # Half a point is a mistake in no one field to Pydantic, but the user can see where.
            mistakes = [
                (name, message)
                for field, message in mistakes
                for name in ([field] if field else POINT)
            ]
        for name, control in self._controls.items():
            own = [message for field, message in mistakes if field == name]
            control.setAccessibleDescription("; ".join(own))
        for names, error in self._errors:
            beside = [mistake for mistake in mistakes if mistake[0] in names]
            messages = {message for _, message in beside}
            same_for_all = len(messages) == 1 and len(beside) == len(names)
            if same_for_all:
                _say(error, messages.pop())
            else:
                _say(error, "\n".join(f"{field}: {message}" for field, message in beside))
        others = [message for field, message in mistakes if field not in self._controls]
        _say(self._problem, "\n".join(others))

    def _show_greys(self) -> None:
        if self._item is None:
            return
        model = self._model
        fields, followed = _fields(model), _settings_followed(model)
        for name, control in self._controls.items():
            info = fields[name]
            default = info.get_default(call_default_factory=True)
            if info.is_required():
                grey = ""
            elif default is not None:
                grey = _shown(default)
            elif any(name in section.model_fields for section in followed):
                grey = self._saved(name, followed)
            elif model is actions.OpenAction and name == "timeout_s":
                grey = self._saved("open_timeout_s", [AppsSettings])
            elif name == MEASURED_FROM:
                grey = DESKTOP
            else:
                grey = "Not set"
            control.setPlaceholderText(grey)


    def _saved(self, name: str, followed: Sequence[type[BaseModel]]) -> str:
        if self._settings is None:
            return "Unknown"
        values = {
            type(section).__name__.removesuffix("Settings").lower(): _shown(getattr(section, name))
            for section in self._settings
            if type(section) in followed and hasattr(section, name)
        }
        if len(set(values.values())) == 1:
            return next(iter(values.values()))
        return " or ".join(f"{value} ({section})" for section, value in values.items())


class _Line(QLineEdit):
    """One line, for a number or a short text."""

    entered = Signal(object)
    """What it has now, or None if it is blank."""

    def __init__(self, read: Callable[[str], object]) -> None:
        super().__init__()
        self.setClearButtonEnabled(True)
        self.textChanged.connect(lambda text: self.entered.emit(read(text)))

    def fill(self, value: object) -> None:
        self.setText(_shown(value))


class _Choice(QComboBox):
    """One of a few values, or none of them, which shows the grey one."""

    entered = Signal(object)

    def __init__(self, choices: Sequence[object]) -> None:
        super().__init__()
        self._choices = list(choices)
        self.addItems([_shown(choice) for choice in choices])
        # Last, so that the arrow keys reach every choice before it.
        self.addItem("(leave blank)")  # `name_blank` can call it something else.
        self.setCurrentIndex(-1)
        self.activated.connect(self._choose)

    def name_blank(self, name: str) -> None:
        self.setItemText(len(self._choices), name)

    def fill(self, value: object) -> None:
        self.setCurrentIndex(self._choices.index(value) if value in self._choices else -1)

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()  # Scrolling the form must not change what the pointer happens to be over.

    def _choose(self, index: int) -> None:
        blank = index == len(self._choices)
        if blank:
            self.setCurrentIndex(-1)
        self.entered.emit(None if blank else self._choices[index])


class _Text(QPlainTextEdit):
    """A text of several lines. Tab goes to the next control, and Ctrl+Tab enters a tab."""

    entered = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setTabChangesFocus(True)
        self.setFixedHeight(TEXT_HEIGHT)
        self.textChanged.connect(lambda: self.entered.emit(self._text() or None))

    def fill(self, value: object) -> None:
        self.setPlainText(str(value))

    def setToolTip(self, text: str) -> None:
        super().setToolTip(f"{text}. Ctrl+Tab enters a tab")

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if (
            event.key() == Qt.Key.Key_Tab
            and event.modifiers() == Qt.KeyboardModifier.ControlModifier
        ):
            self.insertPlainText("\t")
        elif event.matches(QKeySequence.StandardKey.InsertLineSeparator):
            self.insertPlainText("\n")  # Shift+Enter. Qt would use a line break of its own.
        else:
            super().keyPressEvent(event)

    def _text(self) -> str:
        # toPlainText would also turn a no-break space into a plain one.
        return self.document().toRawText().replace("\u2029", "\n")


_Control = _Line | _Choice | _Text | SearchLine | SizeControl


def _control_for(info: FieldInfo) -> _Control:
    # Pydantic takes the outermost Annotated apart, but not one inside a union.
    meaning = Annotated[info.annotation, *info.metadata] if info.metadata else info.annotation
    if choices := _choices(meaning):
        return _Choice(choices)
    plain = _plain(meaning)
    if plain is str:
        return _Line(lambda text: text or None) if info.repr else _Text()
    if plain is int:
        return _Line(_read_whole_number)
    return _Line(_read_number if plain is float else _read_other)


def _choices(meaning: Any) -> Sequence[object]:
    """Every value that a field can have, if they are few."""
    meaning = _without_none(meaning)
    if meaning == FigureName:  # A plain text to Pydantic.
        return FIGURE_CHOICES
    plain = _plain(meaning)
    if plain is bool:
        return (True, False)
    return get_args(plain) if get_origin(plain) is Literal else ()


def _plain(meaning: Any) -> Any:
    """A field's type without None and without its limits."""
    meaning = _without_none(meaning)
    return _plain(get_args(meaning)[0]) if get_origin(meaning) is Annotated else meaning


def _without_none(meaning: Any) -> Any:
    if get_origin(meaning) not in (Union, UnionType):
        return meaning
    others = [each for each in get_args(meaning) if each is not type(None)]
    return others[0] if len(others) == 1 else meaning


def _read_whole_number(text: str) -> object:
    """A whole number, or what was entered if it is not one, for the model to refuse."""
    entered = text.strip()
    try:
        return int(entered) if NUMBER.fullmatch(entered) else entered or None
    except ValueError:
        return entered


def _read_number(text: str) -> object:
    entered = _read_whole_number(text)
    return float(entered) if isinstance(entered, str) and NUMBER.fullmatch(entered) else entered


def _read_other(text: str) -> object:
    """A list or anything else, as JSON writes it, or a text if it is not that."""
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return text.strip() or None


def _models() -> dict[str, type[BaseModel]]:
    """The model of every kind of Action, by its type. Looked up each time, so none is missed."""
    union, *_ = get_args(actions.Action)
    return {model.model_fields["type"].default: model for model in get_args(union)}


def _fields(model: type[BaseModel]) -> dict[str, FieldInfo]:
    """What can be filled in, by the names the Action format uses. A kind's own fields say the
    most, so inherited ones go last."""
    own = model.__annotations__
    fields = [(name, info) for name, info in model.model_fields.items() if name != "type"]
    fields.sort(key=lambda field: field[0] not in own)
    return {info.alias or name: info for name, info in fields}


def _settings_followed(model: type[BaseModel]) -> Sequence[type[BaseModel]]:
    """Which settings a kind uses for its blank fields. Both if that cannot be told, and none
    if it is about an App.

    The models do not say, but a mouse Action nearly always has a point, a button or a setting
    that only the mouse has.
    """
    if issubclass(model, actions.AppAction):
        return []
    fields = model.model_fields
    mouse, keyboard = MouseSettings.model_fields.keys(), KeyboardSettings.model_fields.keys()
    if fields.keys() & {*(mouse - keyboard), *POINT} or any(
        _without_none(info.annotation) == Button for info in fields.values()
    ):
        return [MouseSettings]
    if issubclass(model, actions.PressAction) or fields.keys() & (keyboard - mouse):
        return [KeyboardSettings]
    return [MouseSettings, KeyboardSettings]


def _check(fields: Mapping[str, object]) -> tuple[Any, list[_Mistake]]:
    """The Action that the fields give, or None and every mistake in them."""
    try:
        return _models()[str(fields["type"])].model_validate(fields), []
    except ValidationError as invalid:
        return None, [
            (str(problem["loc"][0]) if problem["loc"] else "", plain_message(problem))
            for problem in invalid.errors()
        ]


def _name_and_unit(field: str) -> tuple[str, str]:
    name, _, unit = field.rpartition("_")
    if unit not in UNITS:
        name, unit = field, ""
    return name.replace("_", " ").capitalize(), unit


def _label(field: str) -> str:
    name, unit = _name_and_unit(field)
    return f"{name} ({unit})" if unit else name


def _shown(value: object) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value).removesuffix(".0") if isinstance(value, float) else str(value)


def _one_line(value: object) -> str:
    return " ".join(_shown(value).split())


def _opened(value: object) -> str:
    """Of what an App is to open, only the site or the file's name."""
    try:
        return _one_line(shown(checked(str(value))))
    except ValueError:
        return _length(value)


def _length(value: object) -> str:
    count = len(str(value))
    return f"{count} character{'' if count == 1 else 's'}"


def _message(text: str = "") -> QLabel:
    """Words for the user, which take no room while there are none."""
    label = QLabel()
    # Otherwise Qt would take a < in them for formatting.
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setText(text)
    if not text:  # But never show it here: without a parent it would be a window of its own.
        label.hide()
    return label


def _say(label: QLabel, text: str) -> None:
    label.setText(text)
    label.setVisible(bool(text))
