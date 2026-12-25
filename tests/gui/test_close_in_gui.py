"""Closing a window from the GUI, and refusing an impossible order there."""

import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QPushButton, QSpinBox, QTreeWidget

from ghostcrawler import (
    Action,
    App,
    ClickAction,
    CloseAction,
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

NOTES = App("Notes", id="notes", location=r"C:\Tools\notes.exe")
CLICK = ClickAction(x=30, y=40, duration_s=0)
SWITCH = SwitchAction(app="Notes", title="shopping")


@pytest.fixture
def notes() -> FakeWindow:
    return FakeWindow(NOTES, "Shopping list")


@pytest.fixture
def diary() -> FakeWindow:
    return FakeWindow(NOTES, "Diary")


@pytest.fixture
def apps(notes: FakeWindow, diary: FakeWindow) -> FakeAppsBackend:
    return FakeAppsBackend([NOTES], [diary, notes])


def run(gui: MainWindow, *actions: Action, selected: int | None = None) -> list[str]:
    """The result shown for each Action, after running all of them or one."""
    gui.show()
    [view] = gui.findChildren(ActionsView)
    [countdown] = view.findChildren(QSpinBox)
    countdown.setValue(0)
    view._actions.load(actions)
    [tree] = view.findChildren(QTreeWidget)
    if selected is not None:
        item = tree.topLevelItem(selected)
        assert item
        tree.setCurrentItem(item)
    name = "Run all" if selected is None else "Run selected"
    [button] = [each for each in view.findChildren(QPushButton) if each.text() == name]
    button.click()
    deadline = time.perf_counter() + 5
    while not button.isEnabled():
        assert time.perf_counter() < deadline
        QTest.qWait(5)
    rows = [tree.topLevelItem(row) for row in range(tree.topLevelItemCount())]
    return [row.text(2) for row in rows if row]


def test_a_list_with_a_close_runs(
    gui: MainWindow, notes: FakeWindow, diary: FakeWindow, keyboard: FakeKeyboardBackend
) -> None:
    results = run(gui, SWITCH, TypeAction(text="milk"), CloseAction())

    assert all(result.startswith("Done") for result in results)
    assert "".join(keyboard.typed) == "milk"
    assert not notes.showing and diary.showing


def test_a_window_that_asks_something_is_left_open(gui: MainWindow, notes: FakeWindow) -> None:
    notes.asks_before_closing = True

    results = run(gui, SWITCH, CloseAction())

    assert "may be asking something" in results[1]
    assert notes.showing


def test_an_impossible_order_is_refused_before_anything_starts(
    gui: MainWindow, mouse: FakeMouseBackend, notes: FakeWindow
) -> None:
    results = run(gui, SWITCH, CloseAction(), CLICK)

    assert results[2].startswith("Failed: The window has just been closed")
    assert results[:2] == ["Not reached"] * 2
    assert mouse.calls == [] and notes.showing


def test_a_close_cannot_run_alone(
    gui: MainWindow, mouse: FakeMouseBackend, notes: FakeWindow, diary: FakeWindow
) -> None:
    results = run(gui, SWITCH, CloseAction(), selected=1)

    assert results[1].startswith("Failed: There is no window to close")
    assert mouse.calls == [] and notes.showing and diary.showing


def test_the_form_has_only_the_waits_of_a_close() -> None:
    form = ActionForm(FakePointPicker())
    edits: list[ListedAction] = []
    form.edited.connect(edits.append)
    item = new_action("close")
    form.edit(item)
    form.show()

    assert summary(item) == "Close"
    fields = {each.accessibleName(): each for each in form.findChildren(QLineEdit)}
    assert list(fields) == ["Wait before (s)", "Wait after (s)"]
    fields["Wait after (s)"].setText("2")
    assert edits[-1].action == CloseAction(wait_after_s=2)
