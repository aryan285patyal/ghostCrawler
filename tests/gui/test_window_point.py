"""Points measured from the Working window, in the form and in a run from the GUI."""

import pytest
from PySide6.QtWidgets import QComboBox, QLabel

from ghostcrawler import App, Area, ClickAction, FakeAppsBackend, FakeWindow, SwitchAction
from ghostcrawler import FakeMouseBackend
from ghostcrawler.gui.action_form import ActionForm, new_action, summary
from ghostcrawler.gui.shared import FakePointPicker, ListedAction
from ghostcrawler.gui.window import MainWindow
from gui.test_switch import entry, run_all

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
CLICK = ClickAction(from_="window", x=30, y=40, duration_s=0)


@pytest.fixture
def apps() -> FakeAppsBackend:
    return FakeAppsBackend([NOTES], [FakeWindow(NOTES, "List", area=Area(100, 200, 900, 800))])


def test_a_point_in_a_window_is_clicked(gui: MainWindow, mouse: FakeMouseBackend) -> None:
    results = run_all(gui, SwitchAction(app="Notes"), CLICK)

    assert results[1].startswith("Done")
    assert (mouse.position().x, mouse.position().y) == (130, 240)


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
    assert choice.placeholderText() == "Not set"

    choice.setCurrentIndex(0)
    choice.activated.emit(0)
    assert edits[-1].action is None
    assert "from needs x and y" in shown(form)
    entry(form, "X").setText("30")
    entry(form, "Y").setText("40")

    assert edits[-1].fields == {"type": "click", "from": "window", "x": 30, "y": 40}
    assert edits[-1].action == ClickAction(from_="window", x=30, y=40)
    assert summary(edits[-1]) == "Click (30, 40), from window"


def test_an_action_from_a_file_shows_its_from() -> None:
    form = ActionForm(FakePointPicker())
    form.edit(ListedAction.of(CLICK))

    [choice] = [each for each in form.findChildren(QComboBox) if each.accessibleName() == "From"]
    assert choice.currentText() == "window"
