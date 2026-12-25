"""Points measured from the Working window, in the form and in a run from the GUI."""

import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton, QSpinBox, QTreeWidget

from ghostcrawler import (
    Action,
    App,
    Area,
    ClickAction,
    FakeAppsBackend,
    FakeMouseBackend,
    FakeWindow,
    Point,
    SwitchAction,
)
from ghostcrawler.gui.action_form import ActionForm, new_action, summary
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.shared import FakePointPicker, ListedAction
from ghostcrawler.gui.window import MainWindow

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
CLICK = ClickAction(from_="window", x=30, y=40, duration_s=0)


@pytest.fixture
def apps() -> FakeAppsBackend:
    return FakeAppsBackend([NOTES], [FakeWindow(NOTES, "List", area=Area(100, 200, 900, 800))])


def run_all(gui: MainWindow, *actions: Action) -> list[str]:
    """The result shown for each Action once the run is over."""
    gui.show()
    [view] = gui.findChildren(ActionsView)
    [countdown] = view.findChildren(QSpinBox)
    countdown.setValue(0)
    view._actions.load(actions)
    [button] = [each for each in view.findChildren(QPushButton) if each.text() == "Run all"]
    button.click()
    deadline = time.perf_counter() + 5
    while not button.isEnabled():
        assert time.perf_counter() < deadline
        QTest.qWait(5)
    [tree] = view.findChildren(QTreeWidget)
    rows = [tree.topLevelItem(row) for row in range(tree.topLevelItemCount())]
    return [row.text(2) for row in rows if row]


def test_a_point_in_a_window_is_clicked(gui: MainWindow, mouse: FakeMouseBackend) -> None:
    results = run_all(gui, SwitchAction(app="Notes"), CLICK)

    assert results[1].startswith("Done")
    assert mouse.position() == Point(130, 240)


def test_a_point_in_a_window_is_refused_without_a_switch(
    gui: MainWindow, mouse: FakeMouseBackend
) -> None:
    assert run_all(gui, CLICK) == ["Failed: from: No Open or Switch comes before it"]
    assert mouse.calls == []


def shown(form: ActionForm) -> list[str]:
    return [label.text() for label in form.findChildren(QLabel) if label.isVisible()]


def test_the_form_calls_the_field_from() -> None:
    form = ActionForm(FakePointPicker())
    edits: list[ListedAction] = []
    form.edited.connect(edits.append)
    form.edit(new_action("click"))
    form.show()
    [choice] = [each for each in form.findChildren(QComboBox) if each.accessibleName() == "From"]
    assert choice.toolTip() == "from in an Action file"
    assert choice.placeholderText() == "desktop"

    choice.setCurrentIndex(0)
    choice.activated.emit(0)
    assert edits[-1].action is None
    assert "from needs x and y" in shown(form)
    for axis, text in (("X", "30"), ("Y", "40")):
        [entry] = [each for each in form.findChildren(QLineEdit) if each.accessibleName() == axis]
        entry.setText(text)

    assert edits[-1].fields == {"type": "click", "from": "window", "x": 30, "y": 40}
    assert edits[-1].action == ClickAction(from_="window", x=30, y=40)
    assert summary(edits[-1]) == "Click (30, 40), from window"


def test_an_action_from_a_file_shows_its_from() -> None:
    form = ActionForm(FakePointPicker())
    form.edit(ListedAction.of(CLICK))

    [choice] = [each for each in form.findChildren(QComboBox) if each.accessibleName() == "From"]
    assert choice.currentText() == "window"
