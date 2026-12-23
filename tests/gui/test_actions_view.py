"""The Actions View, used as a person does, with stand-ins for the runner and point picker."""

import logging
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTreeWidget,
    QWidget,
)

from ghostcrawler import (
    ActionResult,
    ClickAction,
    HoldAction,
    MoveAction,
    Point,
    TypeAction,
)
from ghostcrawler.actions import Action
from ghostcrawler.gui.action_files import ActionFiles
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.shared import FakePointPicker, FakeRunner, RunEnd, Shared
from ghostcrawler.gui.window import MainWindow

DONE = ActionResult(ok=True, start=Point(0, 0), end=Point(1, 2), duration_s=0.52)


class Used:
    def __init__(self, shared: Shared, window: MainWindow) -> None:
        self.shared = shared
        self.window = window
        self.view = ActionsView(shared)
        window.add_view(self.view)
        window.show()
        window.activateWindow()
        QApplication.processEvents()  # Only a window in front has a control with the focus.
        [self.tree] = self.view.findChildren(QTreeWidget)

    def load(self, *actions: Action) -> None:
        self.shared.actions.load(actions)

    def control(self, name: str) -> Any:
        [found] = [
            each
            for each in self.view.findChildren(QWidget)
            if name in (each.accessibleName(), isinstance(each, QPushButton) and each.text())
        ]
        return found

    def press(self, name: str) -> None:
        button = self.control(name)
        assert isinstance(button, QAbstractButton)
        assert button.isEnabled(), f"{name} is disabled"
        button.setFocus()
        QTest.keyClick(button, Qt.Key.Key_Space)

    def add(self, kind: str) -> None:
        """Choose a kind from the menu, which opens in an event loop of its own."""
        [action] = [
            each for each in self.control("Add").menu().actions() if each.text() == kind
        ]
        action.trigger()

    def enter(self, name: str, text: str) -> None:
        control = self.control(name)
        control.setFocus()
        if not isinstance(control, QComboBox):
            QTest.keyClick(control, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(control, text)

    def select(self, number: int) -> None:
        item = self.tree.topLevelItem(number - 1)
        assert item
        self.tree.setCurrentItem(item)

    def column(self, column: int) -> list[str]:
        rows = [self.tree.topLevelItem(row) for row in range(self.tree.topLevelItemCount())]
        return [row.text(column) for row in rows if row]

    @property
    def lines(self) -> list[str]:
        return self.column(1)

    @property
    def results(self) -> list[str]:
        return self.column(2)

    @property
    def selected(self) -> list[str]:
        return [item.text(0) for item in self.tree.selectedItems()]

    def words(self) -> str:
        labels = self.view.findChildren(QLabel)
        return "\n".join(label.text() for label in labels if label.isVisible())


@pytest.fixture
def used(shared: Shared, empty_window: MainWindow) -> Used:
    return Used(shared, empty_window)


def test_a_list_of_every_kind_is_built_with_the_form_and_run(
    used: Used, runner: FakeRunner
) -> None:
    used.add("Move")
    used.enter("X", "1")
    used.enter("Y", "2")
    used.add("Click")
    used.enter("Button", "right")
    used.add("Hold")
    used.enter("Hold (s)", "0.5")
    used.add("Type")
    used.enter("Text", "hello")

    used.press("Run all")

    built = [
        MoveAction(x=1, y=2),
        ClickAction(button="right"),
        HoldAction(hold_s=0.5),
        TypeAction(text="hello"),
    ]
    assert runner.runs == [(built, 3)]
    assert used.lines == [
        "Move (1, 2)", "Click, button right", "Hold 0.5 s", "Type 5 characters"
    ]
    assert used.view.has_unsaved_changes


def test_the_file_controls_are_at_the_top_with_the_shared_list(used: Used) -> None:
    [files] = used.view.findChildren(ActionFiles)
    layout = used.view.layout()
    assert layout
    first = layout.itemAt(0)
    assert first and first.widget() is files


def test_run_selected_gives_the_runner_one_action_after_the_chosen_countdown(
    used: Used, runner: FakeRunner
) -> None:
    used.load(ClickAction(), MoveAction(x=1, y=2), HoldAction(hold_s=1))
    used.select(2)
    countdown = used.control("Countdown")
    assert isinstance(countdown, QSpinBox) and countdown.value() == 3
    countdown.setValue(10)

    used.press("Run selected")

    assert runner.runs == [([MoveAction(x=1, y=2)], 10)]


def test_the_list_cannot_be_run_while_it_has_a_mistake(used: Used, runner: FakeRunner) -> None:
    used.load(ClickAction(), MoveAction(x=1, y=2))
    used.select(2)

    used.enter("X", "ten")

    assert "Input should be a valid integer" in used.words()
    assert used.results == ["", "Has a mistake"]
    assert "Action 2" in used.words()
    assert not used.control("Run all").isEnabled()
    assert not used.control("Run selected").isEnabled()
    used.enter("X", "10")
    assert used.results == ["", ""]
    used.press("Run all")
    assert runner.runs == [([ClickAction(), MoveAction(x=10, y=2)], 3)]


def test_nothing_can_be_run_or_changed_without_actions(used: Used) -> None:
    for name in ["Run all", "Run selected", "Remove", "Duplicate", "Move up", "Move down"]:
        assert not used.control(name).isEnabled()
    assert used.control("Add").isEnabled()


def test_actions_can_be_removed_duplicated_and_reordered(used: Used) -> None:
    first, second, third = ClickAction(), MoveAction(x=1, y=2), HoldAction(hold_s=1)
    used.load(first, second, third)

    used.select(2)
    used.press("Move up")
    assert used.shared.actions.actions == [second, first, third]
    assert used.selected == ["1"] and not used.control("Move up").isEnabled()
    # Not on Move down, where pressing the same key again would undo it.
    assert QApplication.focusWidget() is used.tree
    used.press("Move down")
    used.press("Move down")
    assert used.shared.actions.actions == [first, third, second]
    assert used.selected == ["3"] and not used.control("Move down").isEnabled()
    used.press("Duplicate")
    assert used.shared.actions.actions == [first, third, second, second]
    assert used.selected == ["4"]
    used.enter("X", "9")
    assert used.shared.actions.actions == [first, third, second, MoveAction(x=9, y=2)]
    used.press("Remove")
    assert used.shared.actions.actions == [first, third, second]
    assert used.selected == ["3"] and used.control("X").text() == "1"


def test_the_list_has_keys_of_its_own(used: Used) -> None:
    first, second = ClickAction(), HoldAction(hold_s=1)
    used.load(first, second)
    used.tree.setFocus()

    QTest.keyClick(used.tree, Qt.Key.Key_Down)
    assert used.selected == ["2"]
    QTest.keyClick(used.tree, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert used.shared.actions.actions == [second, first]
    QTest.keyClick(used.tree, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    assert used.shared.actions.actions == [first, second]
    QTest.keyClick(used.tree, Qt.Key.Key_Delete)
    assert used.shared.actions.actions == [first]


def test_every_control_can_be_reached_with_tab(used: Used) -> None:
    used.load(MoveAction(x=1, y=2), MoveAction(x=3, y=4), MoveAction(x=5, y=6))
    used.select(2)
    used.tree.setFocus()
    reached = []

    for _ in range(60):
        focus = QApplication.focusWidget()
        assert focus
        if focus in reached:
            break
        reached.append(focus)
        QTest.keyClick(focus, Qt.Key.Key_Tab)

    controls = [
        each
        for each in used.view.findChildren(QWidget)
        if isinstance(each, (QPushButton, QSpinBox, QComboBox, QTreeWidget))
        or (isinstance(each, QLineEdit) and not isinstance(each.parentWidget(), QSpinBox))
    ]
    assert len(controls) > 20
    assert [each.accessibleName() for each in controls if each not in reached] == []


def test_adding_goes_to_the_first_field_of_the_new_action_after_the_selected_one(
    used: Used,
) -> None:
    used.load(ClickAction(), HoldAction(hold_s=1))
    used.select(1)

    used.add("Move")

    assert used.lines == ["Click", "Move", "Hold 1 s"]
    assert used.selected == ["2"]
    assert QApplication.focusWidget() is used.control("X")


def test_a_list_changed_by_another_part_is_followed(used: Used) -> None:
    used.load(ClickAction(), HoldAction(hold_s=1))
    used.select(2)
    items = used.shared.actions.items

    used.shared.actions.edit([items[1]])
    assert used.lines == ["Hold 1 s"] and used.selected == ["1"]
    assert used.control("Hold (s)").text() == "1"

    used.load(MoveAction(x=7, y=8), ClickAction())
    assert used.selected == ["1"] and used.control("X").text() == "7"
    assert not used.view.has_unsaved_changes

    used.load()
    assert used.lines == [] and used.control("Add").isEnabled()
    assert not used.control("Run all").isEnabled()


def test_looking_at_actions_is_not_an_edit(used: Used) -> None:
    used.load(MoveAction(x=1, y=2, speed="constant"), TypeAction(text="a\nb"), ClickAction())

    for number in (1, 2, 3):
        used.select(number)

    assert not used.view.has_unsaved_changes


def test_the_results_are_shown_beside_their_actions(used: Used, runner: FakeRunner) -> None:
    used.load(ClickAction(), MoveAction(x=1, y=2), HoldAction(hold_s=1))
    used.press("Run all")

    runner.result.emit(1, DONE)
    assert used.results == ["Done in 0.52 s", "", ""]
    failed = DONE.model_copy(update={"ok": False, "error": "The pointer got stuck"})
    runner.result.emit(2, failed)
    runner.end(RunEnd("failed", "The pointer got stuck", 2))

    assert used.results == ["Done in 0.52 s", "Failed: The pointer got stuck", "Not reached"]
    assert "Failed in Action 2: The pointer got stuck" in used.words()
    used.shared.actions.mark_saved()
    assert "Failed in Action 2: The pointer got stuck" in used.words()
    used.press("Remove")
    assert "Failed in Action 2" not in used.words()


def test_a_stop_looks_different_from_a_failure(used: Used, runner: FakeRunner) -> None:
    used.load(ClickAction(), ClickAction(), ClickAction())
    used.press("Run all")
    runner.result.emit(1, DONE)
    runner.end(RunEnd("stopped", "Esc was pressed", 2))
    stopped = used.tree.topLevelItem(1)
    assert stopped
    stop_icon = stopped.icon(2).cacheKey()

    assert used.results == ["Done in 0.52 s", "Stopped: Esc was pressed", "Not reached"]
    assert "Failed" not in used.words()

    used.press("Run all")
    assert used.results == ["", "", ""]
    runner.end(RunEnd("failed", "It is on no monitor", 2))
    assert used.results == ["Not reached", "Failed: It is on no monitor", "Not reached"]
    failed = used.tree.topLevelItem(1)
    assert failed and failed.icon(2).cacheKey() != stop_icon


@pytest.mark.parametrize(
    "end, words",
    [
        (RunEnd("cancelled", "Esc was pressed"), "Cancelled: Esc was pressed"),
        (RunEnd("failed", "The settings file is damaged"), "Failed: The settings file is damaged"),
    ],
)
def test_a_run_that_never_began_blames_no_action(
    used: Used, runner: FakeRunner, end: RunEnd, words: str
) -> None:
    used.load(ClickAction(), ClickAction())
    used.press("Run all")

    runner.end(end)

    assert used.results == ["Not reached", "Not reached"]
    assert words in used.words()


def test_the_result_of_the_selected_action_is_beside_that_one(
    used: Used, runner: FakeRunner
) -> None:
    used.load(ClickAction(), ClickAction(), ClickAction())
    used.select(3)
    used.press("Run selected")
    runner.result.emit(1, DONE)
    runner.end()

    assert used.results == ["", "", "Done in 0.52 s"]
    used.press("Move up")
    assert used.results == ["", "Done in 0.52 s", ""]


def test_a_failure_of_the_selected_action_names_its_number_in_the_list(
    used: Used, runner: FakeRunner
) -> None:
    used.load(ClickAction(), ClickAction(), ClickAction())
    used.select(3)
    used.press("Run selected")

    runner.end(RunEnd("stopped", "Esc was pressed", 1))

    assert "Stopped in Action 3: Esc was pressed" in used.words()


def test_changing_an_action_clears_only_its_own_result(used: Used, runner: FakeRunner) -> None:
    used.load(MoveAction(x=1, y=2), ClickAction())
    used.press("Run all")
    runner.result.emit(1, DONE)
    runner.result.emit(2, DONE)
    runner.end()
    used.select(1)

    used.enter("X", "4")

    assert used.results == ["", "Done in 0.52 s"]


def test_an_action_changed_during_the_run_gets_no_result(used: Used, runner: FakeRunner) -> None:
    used.load(MoveAction(x=1, y=2), ClickAction())
    used.press("Run all")
    used.select(1)
    used.enter("X", "4")

    runner.result.emit(1, DONE)
    runner.result.emit(2, DONE)
    runner.end()

    assert used.results == ["", "Done in 0.52 s"]


def test_nothing_can_be_run_while_something_else_uses_the_mouse(used: Used) -> None:
    used.load(ClickAction())
    used.shared.guard.begin("the Bench", lambda: None)

    assert not used.control("Run all").isEnabled()
    assert not used.control("Run selected").isEnabled()
    assert "Cannot start while the Bench is going on" in used.words()

    used.shared.guard.end()
    assert used.control("Run all").isEnabled()
    assert "Cannot start" not in used.words()


def test_a_run_that_is_refused_before_it_returns_is_shown(
    used: Used, runner: FakeRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole_run = runner.run

    def refuse(actions: Any, countdown_s: float) -> None:
        whole_run(actions, countdown_s)
        runner.end(RunEnd("failed", "It is on no monitor", 1))

    monkeypatch.setattr(runner, "run", refuse)
    used.load(MoveAction(x=1, y=2))

    used.press("Run all")

    assert used.results == ["Failed: It is on no monitor"]
    assert QApplication.focusWidget() is used.control("Run all")


def test_the_button_that_was_pressed_has_the_focus_again_after_the_run(
    used: Used, runner: FakeRunner
) -> None:
    used.load(ClickAction())
    used.press("Run all")

    runner.end()

    assert QApplication.focusWidget() is used.control("Run all")


def test_typed_text_is_nowhere_but_in_the_form(
    used: Used,
    runner: FakeRunner,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    used.add("Type")
    used.enter("Text", "hunter2")
    used.press("Duplicate")
    used.press("Run all")
    runner.result.emit(1, DONE.model_copy(update={"typed_characters": 7}))
    runner.end(RunEnd("stopped", "Esc was pressed", 2))

    shown = [used.words(), used.window.windowTitle(), *used.lines, *used.results]
    for widget in used.view.findChildren(QWidget):
        if not isinstance(widget, QPlainTextEdit):
            shown += [
                widget.toolTip(),
                widget.accessibleName(),
                widget.accessibleDescription(),
                str(widget.property("text")),
            ]
    for row in range(used.tree.topLevelItemCount()):
        item = used.tree.topLevelItem(row)
        assert item
        shown += [str(item.data(column, role)) for column in range(3) for role in range(20)]

    assert used.lines == ["Type 7 characters"] * 2
    assert not any("hunter2" in each for each in shown)
    assert "hunter2" not in caplog.text + "".join(capfd.readouterr())


def test_the_picked_point_goes_into_the_list(used: Used, point_picker: FakePointPicker) -> None:
    point_picker.point = Point(-300, 25)
    used.add("Move")

    used.press("Pick a point")

    assert used.shared.actions.actions == [MoveAction(x=-300, y=25)]
    assert used.lines == ["Move (-300, 25)"]


def test_the_whole_gui_has_the_actions_view(gui: MainWindow) -> None:
    gui.show()

    [view] = gui.findChildren(ActionsView)
    assert view.isVisible()
