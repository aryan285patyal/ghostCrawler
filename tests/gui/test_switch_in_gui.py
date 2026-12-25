"""Switching to a window from the GUI."""

import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QLineEdit, QPushButton, QSpinBox, QTreeWidget, QWidget

from ghostcrawler import (
    Action,
    App,
    ClickAction,
    FakeAppsBackend,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeWindow,
    SwitchAction,
    TypeAction,
)
from ghostcrawler.gui.action_form import ActionForm, new_action, summary
from ghostcrawler.gui.actions_view import ActionsView
from ghostcrawler.gui.shared import FakePointPicker, ListedAction
from ghostcrawler.gui.window import MainWindow
from ghostcrawler.settings_file import save_setting

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
BROWSER = App("Browser", id="browser", location=r"C:\Tools\browser.exe")
CLICK = ClickAction(x=30, y=40, duration_s=0)


@pytest.fixture
def notes() -> FakeWindow:
    return FakeWindow(NOTES, "Shopping list")


@pytest.fixture
def apps(notes: FakeWindow) -> FakeAppsBackend:
    return FakeAppsBackend([NOTES, BROWSER], [FakeWindow(BROWSER, "Example page"), notes])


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


def test_a_list_with_a_switch_runs(
    gui: MainWindow,
    apps: FakeAppsBackend,
    notes: FakeWindow,
    mouse: FakeMouseBackend,
    keyboard: FakeKeyboardBackend,
) -> None:
    results = run_all(gui, SwitchAction(app="notes"), CLICK, TypeAction(text="milk"))

    assert all(result.startswith("Done") for result in results)
    assert apps.front is notes
    assert ("press", "left") in mouse.calls
    assert "".join(keyboard.typed) == "milk"


def test_an_unknown_app_is_refused_before_anything_starts(
    gui: MainWindow, mouse: FakeMouseBackend
) -> None:
    results = run_all(gui, CLICK, SwitchAction(app="Notse"))

    assert results[0] == "Not reached"
    assert results[1].startswith('Failed: app: There is no App called "Notse"')
    assert mouse.calls == []


def test_the_form_fills_in_a_switch() -> None:
    save_setting("mouse.wait_before_s", "3")
    form = ActionForm(FakePointPicker())
    edits: list[ListedAction] = []
    form.edited.connect(edits.append)
    form.edit(new_action("switch"))
    form.show()

    entry(form, "App").setText("Notes")
    entry(form, "Title").setText("list")

    assert edits[-1].action == SwitchAction(app="Notes", title="list")
    assert summary(edits[-1]) == "Switch, app Notes, title list"
    # The saved waits are for the mouse and keyboard, and a Switch does not follow them.
    assert entry(form, "Wait before (s)").placeholderText() == "Not set"
    # It has no point, whose From is another list to choose from.
    assert [each.accessibleName() for each in form.findChildren(QComboBox)] == ["Size"]


def entry(form: QWidget, name: str) -> QLineEdit:
    [found] = [each for each in form.findChildren(QLineEdit) if each.accessibleName() == name]
    return found
