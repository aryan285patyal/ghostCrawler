"""The form for one Action, used as a person does, with a stand-in for the point picker."""

from collections.abc import Callable
from typing import Annotated, Any, Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QWidget,
)

from ghostcrawler import (
    ClickAction,
    HoldAction,
    MoveAction,
    Point,
    TypeAction,
    actions,
)
from ghostcrawler.gui.action_form import ActionForm, kinds_of_action, new_action, summary
from ghostcrawler.gui.shared import FakePointPicker, ListedAction, PointPicker
from ghostcrawler.settings import FigureName, Seconds
from ghostcrawler.settings_file import reset_settings, save_setting, settings_path


class Used:
    """A form that is showing, with what it has reported."""

    def __init__(self, picker: PointPicker) -> None:
        self.form = ActionForm(picker)
        self.edits: list[ListedAction] = []
        self.form.edited.connect(self.edits.append)
        self.form.resize(400, 600)
        self.form.show()

    def start(self, kind: str) -> None:
        self.form.edit(new_action(kind))

    def control(self, name: str) -> Any:
        [found] = [
            each for each in self.form.findChildren(QWidget) if each.accessibleName() == name
        ]
        return found

    def enter(self, name: str, text: str) -> None:
        """Replace what a control has by using the keyboard."""
        control = self.control(name)
        control.setFocus()
        if isinstance(control, QComboBox):
            QTest.keyClicks(control, text)
            return
        QTest.keyClick(control, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(control, Qt.Key.Key_Delete)
        QTest.keyClicks(control, text)

    def press(self, name: str) -> None:
        button = self.control(name)
        assert isinstance(button, QAbstractButton)
        QTest.keyClick(button, Qt.Key.Key_Space)

    def grey(self, name: str) -> str:
        control = self.control(name)
        blank = control.currentIndex() == -1 if isinstance(control, QComboBox) else not control.text()
        assert blank, f"{name} is filled in"
        return str(control.placeholderText())

    def words(self) -> list[str]:
        return [
            label.text()
            for label in self.form.findChildren(QLabel)
            if label.isVisible() and label.text()
        ]

    @property
    def last(self) -> ListedAction:
        return self.edits[-1]


@pytest.fixture
def used(point_picker: FakePointPicker) -> Used:
    return Used(point_picker)


def test_a_move_can_be_filled_in(used: Used) -> None:
    used.start("move")

    used.enter("X", "-640")
    used.enter("Y", "400")
    used.enter("Duration (s)", "0.8")
    used.enter("Speed", "con")
    used.enter("Figure", "circ")
    used.enter("Hold", "right")

    assert used.last.action == MoveAction(
        x=-640, y=400, duration_s=0.8, speed="constant", figure="circle", hold="right"
    )


def test_blank_fields_are_not_set_on_the_action(used: Used) -> None:
    used.start("move")
    used.enter("X", "1")
    used.enter("Y", "2")
    used.enter("Seed", "7")
    used.enter("Seed", "")

    assert used.last.fields == {"type": "move", "x": 1, "y": 2}
    assert used.last.action is not None
    assert used.last.action.model_fields_set == {"type", "x", "y"}


def test_a_choice_can_be_cleared_with_the_keyboard(used: Used) -> None:
    used.start("click")
    button = used.control("Button")
    assert used.grey("Button") == "left"

    QTest.keyClick(button, Qt.Key.Key_Down)
    QTest.keyClick(button, Qt.Key.Key_Down)
    assert used.last.fields == {"type": "click", "button": "right"}
    QTest.keyClick(button, Qt.Key.Key_Down)

    assert used.last.fields == {"type": "click"}
    assert used.grey("Button") == "left"


def test_an_action_is_shown_as_it_is_and_editing_one_field_keeps_the_others(used: Used) -> None:
    used.form.edit(ListedAction.of(ClickAction(x=3, y=4, button="right", curve_std=0.1 + 0.2)))

    assert used.control("X").text() == "3"
    assert used.control("Button").currentText() == "right"
    assert used.edits == []

    used.enter("Y", "5")
    assert used.last.action == ClickAction(x=3, y=5, button="right", curve_std=0.1 + 0.2)


def test_grey_values_follow_the_saved_settings_each_time_it_is_shown(used: Used) -> None:
    save_setting("mouse.duration_s", "2")
    save_setting("mouse.wait_before_s", "3")
    save_setting("keyboard.wait_before_s", "4")
    used.start("move")
    assert used.grey("Duration (s)") == "0.5"

    used.form.hide()
    used.form.show()

    assert used.grey("Duration (s)") == "2"
    assert used.grey("Speed") == "natural"
    assert used.grey("Figure at") == "Not set"
    assert used.grey("Wait before (s)") == "3"
    used.start("hold")
    assert used.grey("Wait before (s)") == "3"
    used.start("type")
    assert used.grey("Wait before (s)") == "4"
    assert used.grey("Words per minute") == "80"
    assert used.edits == []


def test_a_damaged_settings_file_is_explained_and_the_form_still_works(used: Used) -> None:
    settings_path().parent.mkdir(parents=True, exist_ok=True)
    settings_path().write_text("[mouse]\nduration_s = -1\n", encoding="utf-8")
    used.start("click")

    used.form.hide()
    used.form.show()

    assert any("mouse.duration_s" in words for words in used.words())
    assert used.grey("Duration (s)") == "Unknown"
    assert used.grey("Button") == "left"
    used.enter("Duration (s)", "1")
    assert used.last.action == ClickAction(duration_s=1)

    reset_settings()
    used.form.hide()
    used.form.show()
    assert not any("mouse.duration_s" in words for words in used.words())
    used.enter("Duration (s)", "")
    assert used.grey("Duration (s)") == "0.5"


@pytest.mark.parametrize(
    "name, text, message",
    [
        ("Curve std", "2", "Input should be less than or equal to 1"),
        ("Curve std", "a lot", "Input should be a valid number"),
        ("Seed", "1.5", "Input should be a valid integer"),
        ("Figure at", "nan", "Input should be a valid number"),
    ],
)
def test_a_mistake_is_shown_beside_its_field_until_it_is_corrected(
    used: Used, name: str, text: str, message: str
) -> None:
    used.start("click")

    used.enter(name, text)

    assert used.last.action is None
    control = used.control(name)
    [beside] = [
        label for label in used.form.findChildren(QLabel)
        if label.isVisible() and label.text() == message
    ]
    assert beside.parentWidget() is control.parentWidget()
    assert control.accessibleDescription() == message
    used.enter(name, "1")
    assert used.last.action is not None
    assert message not in used.words()


def test_a_mistake_is_still_there_when_the_action_is_shown_again(used: Used) -> None:
    used.start("click")
    used.enter("Seed", "many")
    mistaken = used.last

    used.start("hold")
    used.form.edit(mistaken)

    assert used.control("Seed").text() == "many"
    assert "Input should be a valid integer" in used.words()


def test_a_mistaken_whole_number_is_shown_again_as_it_was_entered(used: Used) -> None:
    used.start("move")
    used.enter("X", "1.0")
    mistaken = used.last

    used.start("hold")
    used.form.edit(mistaken)

    assert used.control("X").text() == "1.0"


def test_choosing_what_is_already_chosen_is_not_an_edit(used: Used) -> None:
    used.form.edit(ListedAction.of(ClickAction(button="right")))

    button = used.control("Button")
    button.showPopup()
    QTest.keyClick(button.view(), Qt.Key.Key_Return)

    assert button.currentText() == "right"
    assert used.edits == []


def test_half_a_point_is_explained_beside_the_point(used: Used) -> None:
    used.start("click")

    used.enter("X", "5")

    assert used.last.action is None
    assert "x and y must be given together" in used.words()


def test_a_mistake_in_a_point_says_which_half_it_is_in(used: Used) -> None:
    used.form.edit(ListedAction.of(MoveAction(x=1, y=2)))

    used.enter("Y", "ten")

    assert "y: Input should be a valid integer" in used.words()


def test_a_new_action_names_the_fields_it_needs(used: Used) -> None:
    used.start("hold")

    assert "Field required" in used.words()
    used.enter("Hold (s)", "2")
    assert used.last.action == HoldAction(hold_s=2)


def test_the_picked_point_fills_in_x_and_y(used: Used, point_picker: FakePointPicker) -> None:
    point_picker.point = Point(-300, 25)
    used.start("move")

    used.press("Pick a point")

    assert used.last.action == MoveAction(x=-300, y=25)
    assert (used.control("X").text(), used.control("Y").text()) == ("-300", "25")


def test_cancelling_the_picker_leaves_the_point_as_it_was(
    used: Used, point_picker: FakePointPicker
) -> None:
    used.form.edit(ListedAction.of(MoveAction(x=1, y=2)))

    used.press("Pick a point")

    assert point_picker.times_asked == 1
    assert used.edits == []
    assert (used.control("X").text(), used.control("Y").text()) == ("1", "2")


def test_a_point_picked_for_an_action_that_is_no_longer_shown_is_dropped() -> None:
    class SlowPicker(FakePointPicker):
        during: Callable[[], None]

        def pick(self) -> Point | None:
            self.during()
            QApplication.processEvents()
            return Point(9, 9)

    picker = SlowPicker()
    used = Used(picker)
    picker.during = lambda: used.form.edit(ListedAction.of(ClickAction(x=1, y=2)))
    used.start("move")

    used.press("Pick a point")

    assert used.edits == []
    assert used.control("X").text() == "1"


def test_text_to_type_can_have_lines_tabs_and_odd_spaces(used: Used) -> None:
    used.start("type")
    text = used.control("Text")
    text.setFocus()

    QTest.keyClicks(text, "one")
    QTest.keyClick(text, Qt.Key.Key_Return)
    QTest.keyClicks(text, "two")
    QTest.keyClick(text, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(text, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
    text.insertPlainText("a\u00a0b ")

    assert used.last.action == TypeAction(text="one\ntwo\n\ta\u00a0b ")


def test_editing_a_text_keeps_the_characters_that_were_not_touched(used: Used) -> None:
    used.form.edit(ListedAction.of(TypeAction(text="a\u2028b\u00a0c")))

    QTest.keyClicks(used.control("Text"), "z")

    assert used.last.action == TypeAction(text="za\u2028b\u00a0c")


def test_tab_leaves_the_text_so_that_the_rest_can_be_reached(used: Used) -> None:
    used.start("type")
    used.form.activateWindow()
    text = used.control("Text")
    text.setFocus()

    QTest.keyClick(text, Qt.Key.Key_Tab)

    assert used.form.focusWidget() is not text
    assert used.edits == []


def test_text_to_type_can_be_hidden_and_stays_hidden_for_the_next_one(used: Used) -> None:
    used.form.edit(ListedAction.of(TypeAction(text="hunter2")))
    text = used.control("Text")
    assert isinstance(text, QPlainTextEdit) and text.isVisible()

    used.press("Hide text")

    assert not text.isVisible()
    assert "7 characters, hidden" in used.words()
    used.form.edit(ListedAction.of(TypeAction(text="secret")))
    assert not used.control("Text").isVisible()
    used.press("Hide text")
    assert used.control("Text").isVisible()
    assert used.control("Text").toPlainText() == "secret"
    assert used.edits == []


def test_the_mistake_in_a_text_does_not_repeat_it(used: Used) -> None:
    used.form.edit(ListedAction({"type": "type", "text": "hunter2\x1b"}, None))

    assert "has a control character that cannot be typed" in used.words()
    assert not any("hunter2" in words for words in used.words())


class ScrollAction(BaseModel):
    """A made-up kind of Action, with every sort of field."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    wait_before_s: Seconds | None = None
    type: Literal["scroll_far"] = "scroll_far"
    direction: Literal["up", "down"]
    notches: Annotated[int, Field(ge=1)] = 3
    smooth: bool = True
    note: str | None = None
    code: Annotated[str | None, Field(repr=False)] = None
    shape: FigureName = "none"
    keys: list[str] | None = None


@pytest.fixture
def made_up_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    union = Annotated[MoveAction | ScrollAction, Field(discriminator="type")]
    monkeypatch.setattr(actions, "Action", union)


@pytest.mark.usefixtures("made_up_kind")
def test_a_kind_of_action_added_later_gets_a_working_form(used: Used) -> None:
    assert kinds_of_action() == {"move": "Move", "scroll_far": "Scroll far"}
    used.start("scroll_far")

    assert used.grey("Notches") == "3"
    assert used.grey("Smooth") == "yes"
    used.enter("Direction", "down")
    used.enter("Notches", "0")
    assert "Input should be greater than or equal to 1" in used.words()
    used.enter("Notches", "5")
    used.enter("Smooth", "no")
    used.enter("Note", "12")
    used.enter("Keys", '["a", "b"]')
    used.enter("Code", "hunter2")
    used.enter("Shape", "circ")

    built: object = used.last.action
    assert built == ScrollAction(
        direction="down", notches=5, smooth=False, note="12", code="hunter2", shape="circle", keys=["a", "b"]
    )
    assert summary(used.last) == (
        "Scroll far 7 characters, direction down, notches 5, smooth no, note 12, shape circle, "
        'keys ["a", "b"]'
    )


@pytest.mark.parametrize(
    "action, line",
    [
        (MoveAction(x=-5, y=6), "Move (-5, 6)"),
        (MoveAction(x=1, y=2, hold="left", duration_s=2), "Move (1, 2), hold left, duration 2 s"),
        (ClickAction(), "Click"),
        (HoldAction(hold_s=1.5), "Hold 1.5 s"),
        (TypeAction(text="hunter2"), "Type 7 characters"),
        (TypeAction(text="h", words_per_minute=90), "Type 1 character, words per minute 90"),
    ],
)
def test_an_action_is_summed_up_in_one_line(action: actions.Action, line: str) -> None:
    assert summary(ListedAction.of(action)) == line


@pytest.mark.usefixtures("made_up_kind")
def test_a_kind_that_could_follow_either_settings_shows_both_if_they_differ(used: Used) -> None:
    used.start("scroll_far")
    assert used.grey("Wait before (s)") == "0"

    save_setting("mouse.wait_before_s", "3")
    used.form.hide()
    used.form.show()

    assert used.grey("Wait before (s)") == "3 (mouse) or 0 (keyboard)"


def test_an_unfinished_action_is_summed_up_too() -> None:
    assert summary(new_action("move")) == "Move"
    half = ListedAction({"type": "click", "x": "t\nen"}, None)
    assert summary(half) == "Click (t en, ?)"


def test_nothing_is_shown_without_an_action(used: Used) -> None:
    used.start("move")

    used.form.edit(None)

    assert used.form.findChildren(QLineEdit) == []
    assert used.words() == ["Add an Action, or select one to edit it."]


def test_no_part_of_the_form_flashes_up_as_a_window_of_its_own(used: Used) -> None:
    flashed: list[QObject] = []

    class Watcher(QObject):
        def eventFilter(self, watched: QObject, event: QEvent) -> bool:
            if isinstance(watched, QWidget) and event.type() == QEvent.Type.Show:
                if watched.isWindow():
                    flashed.append(watched)
            return False

    watcher = Watcher()
    app = QApplication.instance()
    assert app
    app.installEventFilter(watcher)
    for _ in range(2):
        for kind in kinds_of_action():
            used.start(kind)
        used.start("type")
        used.press("Hide text")
        used.form.edit(None)
    app.removeEventFilter(watcher)

    assert flashed == []


def test_what_an_action_is_to_find_is_shown_and_kept(used: Used) -> None:
    item = ListedAction.of(ClickAction(find="the Search button", monitor=2))

    used.form.edit(item)
    used.enter("Button", "r")

    assert used.last.action == ClickAction(find="the Search button", monitor=2, button="right")
    assert summary(item) == "Click, find the Search button, monitor 2"
